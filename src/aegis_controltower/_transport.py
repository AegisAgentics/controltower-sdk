"""Synchronous and asynchronous HTTP transports for the SDK GraphQL boundary."""

from __future__ import annotations

import asyncio
import math
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, BinaryIO

import httpx

from ._config import ClientConfig
from ._types import JsonValue
from ._version import __version__
from .exceptions import ControlTowerError, RequestError, _exception_from_error

_RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})
_IDEMPOTENT_MUTATIONS = frozenset({"addGroupMember", "removeGroupMember"})
_IDEMPOTENT_INGESTION_MUTATIONS = frozenset({"ingestText", "ingestUri", "ingestFileReference"})
_CHUNK_SIZE = 64 * 1024
_MUTATION_PATTERN = re.compile(r"^\s*(?:(?:#[^\n]*\n)\s*)*mutation\b", re.IGNORECASE)


def _request_payload(
    operation_name: str,
    query: str,
    variables: Mapping[str, JsonValue],
) -> dict[str, Any]:
    return {
        "operationName": operation_name,
        "query": query,
        "variables": dict(variables),
    }


def _without_comments_and_strings(query: str) -> str:
    sanitized = list(query)
    index = 0
    while index < len(query):
        if query[index] == "#":
            end = query.find("\n", index)
            end = len(query) if end < 0 else end
            sanitized[index:end] = " " * (end - index)
            index = end
            continue
        if query.startswith('"""', index):
            end = query.find('"""', index + 3)
            end = len(query) - 3 if end < 0 else end
            stop = min(len(query), end + 3)
            sanitized[index:stop] = " " * (stop - index)
            index = stop
            continue
        if query[index] == '"':
            cursor = index + 1
            while cursor < len(query):
                if query[cursor] == "\\":
                    cursor += 2
                    continue
                cursor += 1
                if query[cursor - 1] == '"':
                    break
            sanitized[index:cursor] = " " * (cursor - index)
            index = cursor
            continue
        index += 1
    return "".join(sanitized)


def _root_fields(query: str) -> frozenset[str]:
    sanitized = _without_comments_and_strings(query)
    fields: set[str] = set()
    selection_depth = 0
    parenthesis_depth = 0
    started = False
    index = 0
    while index < len(sanitized):
        character = sanitized[index]
        if character == "(":
            parenthesis_depth += 1
        elif character == ")":
            parenthesis_depth = max(0, parenthesis_depth - 1)
        elif character == "{" and parenthesis_depth == 0:
            selection_depth += 1
            started = True
        elif character == "}" and parenthesis_depth == 0 and started:
            selection_depth -= 1
            if selection_depth == 0:
                break
        elif (
            started
            and selection_depth == 1
            and parenthesis_depth == 0
            and (character.isalpha() or character == "_")
        ):
            end = index + 1
            while end < len(sanitized) and (sanitized[end].isalnum() or sanitized[end] == "_"):
                end += 1
            fields.add(sanitized[index:end])
            index = end
            continue
        index += 1
    return frozenset(fields)


def _has_idempotency_key(value: JsonValue) -> bool:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if key == "idempotencyKey" and isinstance(item, str) and bool(item.strip()):
                return True
            if _has_idempotency_key(item):
                return True
    elif isinstance(value, list):
        return any(_has_idempotency_key(item) for item in value)
    return False


def _may_retry(query: str, variables: Mapping[str, JsonValue]) -> bool:
    sanitized = _without_comments_and_strings(query)
    if _MUTATION_PATTERN.search(sanitized) is None:
        return True
    root_fields = _root_fields(sanitized)
    if root_fields & _IDEMPOTENT_MUTATIONS:
        return True
    return bool(root_fields & _IDEMPOTENT_INGESTION_MUTATIONS) and any(
        _has_idempotency_key(value) for value in variables.values()
    )


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) and parsed >= 0 else None


def _header_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    seconds = _safe_float(value)
    if seconds is not None:
        return seconds
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def _response_payload(response: httpx.Response) -> Mapping[str, Any] | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload if isinstance(payload, Mapping) else None


def _graphql_retry_after(payload: Mapping[str, Any] | None) -> float | None:
    if payload is None:
        return None
    errors = payload.get("errors")
    if not isinstance(errors, list) or not errors or not isinstance(errors[0], Mapping):
        return None
    extensions = errors[0].get("extensions")
    if not isinstance(extensions, Mapping):
        return None
    details = extensions.get("details")
    if not isinstance(details, Mapping):
        return None
    return _safe_float(details.get("retryAfter"))


def _retry_after(
    response: httpx.Response, payload: Mapping[str, Any] | None = None
) -> float | None:
    values = (
        _header_retry_after(response.headers.get("Retry-After")),
        _graphql_retry_after(payload if payload is not None else _response_payload(response)),
    )
    parsed = [value for value in values if value is not None]
    return max(parsed) if parsed else None


def _response_request_id(response: httpx.Response, fallback: str) -> str:
    return response.headers.get("X-Request-ID") or fallback


def _decode_response(
    response: httpx.Response, fallback_request_id: str
) -> tuple[dict[str, Any], str]:
    payload = _response_payload(response)
    response_request_id = _response_request_id(response, fallback_request_id)
    if payload is None:
        error = _exception_from_error(
            message=(
                "ControlTower returned an invalid response"
                if response.status_code < 500
                else "ControlTower service is unavailable"
            ),
            code=None,
            request_id=response_request_id,
            status_code=response.status_code,
            details=None,
            retry_after=_retry_after(response),
        )
        raise error

    errors = payload.get("errors")
    if errors:
        if not isinstance(errors, list) or not isinstance(errors[0], Mapping):
            raise RequestError(
                "ControlTower returned malformed GraphQL errors",
                request_id=response_request_id,
                status_code=response.status_code,
            )
        first = errors[0]
        message = first.get("message")
        extensions = first.get("extensions")
        if not isinstance(message, str):
            message = "ControlTower operation failed"
        if not isinstance(extensions, Mapping):
            extensions = {}
        code_value = extensions.get("code")
        code = code_value if isinstance(code_value, str) else None
        extension_request_id = extensions.get("requestId")
        if isinstance(extension_request_id, str) and extension_request_id:
            response_request_id = extension_request_id
        details_value = extensions.get("details")
        details = details_value if isinstance(details_value, Mapping) else None
        raise _exception_from_error(
            message=message,
            code=code,
            request_id=response_request_id,
            status_code=response.status_code,
            details=details,
            retry_after=_retry_after(response, payload),
        )

    if response.status_code >= 400:
        raise _exception_from_error(
            message=(
                "ControlTower request was rejected"
                if response.status_code < 500
                else "ControlTower service is unavailable"
            ),
            code=None,
            request_id=response_request_id,
            status_code=response.status_code,
            details=None,
            retry_after=_retry_after(response, payload),
        )
    data = payload.get("data")
    if not isinstance(data, Mapping):
        raise RequestError(
            "ControlTower returned a malformed GraphQL response",
            request_id=response_request_id,
            status_code=response.status_code,
        )
    return dict(data), response_request_id


def _iter_stream(stream: BinaryIO) -> Iterator[bytes]:
    while chunk := stream.read(_CHUNK_SIZE):
        yield chunk


async def _aiter_stream(stream: BinaryIO) -> AsyncIterator[bytes]:
    while chunk := await asyncio.to_thread(stream.read, _CHUNK_SIZE):
        yield chunk


class GraphQLTransport:
    """Synchronous HTTP transport for ControlTower GraphQL and uploads.

    The transport closes its underlying HTTP client when `close()` or the context manager exits,
    including a client supplied by the caller.
    """

    def __init__(
        self,
        config: ClientConfig,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        request_id_factory: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        """Initialize the synchronous transport.

        Args:
            config: Validated client configuration.
            client: Optional injectable HTTP client. The transport owns and closes it.
            sleep: Injectable blocking delay function used between retries.
            request_id_factory: Injectable request identifier generator.
        """
        self._config = config
        self._client = client or httpx.Client(timeout=config.timeout)
        self._sleep = sleep
        self._request_id_factory = request_id_factory
        self.last_request_id: str | None = None

    def __enter__(self) -> GraphQLTransport:
        """Enter the synchronous transport context."""
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """Close HTTP resources when leaving the transport context."""
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        """Execute one GraphQL operation.

        Args:
            operation_name: GraphQL operation name.
            query: Version-controlled GraphQL document.
            variables: JSON-compatible operation variables.

        Returns:
            The GraphQL `data` object.

        Raises:
            ControlTowerError: If the request or operation fails.
        """
        request_id = self._request_id_factory()
        may_retry = _may_retry(query, variables)
        headers = self._graphql_headers(request_id)
        payload = _request_payload(operation_name, query, variables)
        for attempt in range(1, self._config.retry_policy.total_attempts + 1):
            try:
                response = self._client.post(
                    self._config.endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self._config.timeout,
                )
            except httpx.TimeoutException:
                self.last_request_id = request_id
                raise RequestError(
                    "ControlTower request timed out", request_id=request_id
                ) from None
            except httpx.ConnectError:
                if may_retry and attempt < self._config.retry_policy.total_attempts:
                    self._sleep(self._config.retry_policy.delay_for_retry(attempt))
                    continue
                self.last_request_id = request_id
                raise RequestError(
                    "Could not connect to ControlTower", request_id=request_id
                ) from None
            except httpx.RequestError:
                self.last_request_id = request_id
                raise RequestError("ControlTower request failed", request_id=request_id) from None

            self.last_request_id = _response_request_id(response, request_id)
            if (
                may_retry
                and response.status_code in _RETRYABLE_STATUSES
                and attempt < self._config.retry_policy.total_attempts
            ):
                self._sleep(
                    self._config.retry_policy.delay_for_retry(attempt, _retry_after(response))
                )
                continue
            try:
                data, self.last_request_id = _decode_response(response, request_id)
            except ControlTowerError as exc:
                self.last_request_id = exc.request_id or self.last_request_id
                raise
            return data
        raise RequestError("ControlTower request failed", request_id=request_id)

    def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> None:
        """Stream raw file bytes to a delegated upload URL.

        Args:
            url: Delegated upload URL returned by GraphQL.
            token: Short-lived delegated upload token.
            stream: Binary stream read in bounded chunks.
            content_length: Exact byte length declared to the server.
            content_type: File MIME type.

        Raises:
            ControlTowerError: If the upload request fails.
        """
        request_id = self._request_id_factory()
        try:
            response = self._client.put(
                url,
                headers=self._upload_headers(token, request_id, content_length, content_type),
                content=_iter_stream(stream),
                timeout=self._config.timeout,
            )
        except httpx.TimeoutException:
            self.last_request_id = request_id
            raise RequestError("ControlTower upload timed out", request_id=request_id) from None
        except httpx.RequestError:
            self.last_request_id = request_id
            raise RequestError("ControlTower upload failed", request_id=request_id) from None
        self.last_request_id = _response_request_id(response, request_id)
        if not response.is_success:
            raise _exception_from_error(
                message=(
                    "ControlTower upload was rejected"
                    if response.status_code < 500
                    else "ControlTower upload service is unavailable"
                ),
                code=None,
                request_id=self.last_request_id,
                status_code=response.status_code,
                details=None,
                retry_after=_retry_after(response),
            )

    def _graphql_headers(self, request_id: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._config.api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": f"aegis-controltower-python/{__version__}",
            "X-Request-ID": request_id,
        }

    def _upload_headers(
        self,
        token: str,
        request_id: str,
        content_length: int,
        content_type: str,
    ) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Length": str(content_length),
            "Content-Type": content_type,
            "User-Agent": f"aegis-controltower-python/{__version__}",
            "X-Request-ID": request_id,
        }


class AsyncGraphQLTransport:
    """Asynchronous HTTP transport for ControlTower GraphQL and uploads.

    The transport closes its underlying HTTP client when `aclose()` or the async context manager
    exits, including a client supplied by the caller.
    """

    def __init__(
        self,
        config: ClientConfig,
        *,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        request_id_factory: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        """Initialize the asynchronous transport.

        Args:
            config: Validated client configuration.
            client: Optional injectable async HTTP client. The transport owns and closes it.
            sleep: Injectable async delay function used between retries.
            request_id_factory: Injectable request identifier generator.
        """
        self._config = config
        self._client = client or httpx.AsyncClient(timeout=config.timeout)
        self._sleep = sleep
        self._request_id_factory = request_id_factory
        self.last_request_id: str | None = None

    async def __aenter__(self) -> AsyncGraphQLTransport:
        """Enter the asynchronous transport context."""
        return self

    async def __aexit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """Close HTTP resources when leaving the async transport context."""
        await self.aclose()

    async def aclose(self) -> None:
        """Close the underlying asynchronous HTTP client."""
        await self._client.aclose()

    async def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        """Execute one GraphQL operation asynchronously.

        Args:
            operation_name: GraphQL operation name.
            query: Version-controlled GraphQL document.
            variables: JSON-compatible operation variables.

        Returns:
            The GraphQL `data` object.

        Raises:
            ControlTowerError: If the request or operation fails.
        """
        request_id = self._request_id_factory()
        may_retry = _may_retry(query, variables)
        headers = self._graphql_headers(request_id)
        payload = _request_payload(operation_name, query, variables)
        for attempt in range(1, self._config.retry_policy.total_attempts + 1):
            try:
                response = await self._client.post(
                    self._config.endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self._config.timeout,
                )
            except httpx.TimeoutException:
                self.last_request_id = request_id
                raise RequestError(
                    "ControlTower request timed out", request_id=request_id
                ) from None
            except httpx.ConnectError:
                if may_retry and attempt < self._config.retry_policy.total_attempts:
                    await self._sleep(self._config.retry_policy.delay_for_retry(attempt))
                    continue
                self.last_request_id = request_id
                raise RequestError(
                    "Could not connect to ControlTower", request_id=request_id
                ) from None
            except httpx.RequestError:
                self.last_request_id = request_id
                raise RequestError("ControlTower request failed", request_id=request_id) from None

            self.last_request_id = _response_request_id(response, request_id)
            if (
                may_retry
                and response.status_code in _RETRYABLE_STATUSES
                and attempt < self._config.retry_policy.total_attempts
            ):
                await self._sleep(
                    self._config.retry_policy.delay_for_retry(attempt, _retry_after(response))
                )
                continue
            try:
                data, self.last_request_id = _decode_response(response, request_id)
            except ControlTowerError as exc:
                self.last_request_id = exc.request_id or self.last_request_id
                raise
            return data
        raise RequestError("ControlTower request failed", request_id=request_id)

    async def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> None:
        """Stream raw file bytes to a delegated upload URL asynchronously.

        Args:
            url: Delegated upload URL returned by GraphQL.
            token: Short-lived delegated upload token.
            stream: Binary stream read in bounded chunks.
            content_length: Exact byte length declared to the server.
            content_type: File MIME type.

        Raises:
            ControlTowerError: If the upload request fails.
        """
        request_id = self._request_id_factory()
        try:
            response = await self._client.put(
                url,
                headers=self._upload_headers(token, request_id, content_length, content_type),
                content=_aiter_stream(stream),
                timeout=self._config.timeout,
            )
        except httpx.TimeoutException:
            self.last_request_id = request_id
            raise RequestError("ControlTower upload timed out", request_id=request_id) from None
        except httpx.RequestError:
            self.last_request_id = request_id
            raise RequestError("ControlTower upload failed", request_id=request_id) from None
        self.last_request_id = _response_request_id(response, request_id)
        if not response.is_success:
            raise _exception_from_error(
                message=(
                    "ControlTower upload was rejected"
                    if response.status_code < 500
                    else "ControlTower upload service is unavailable"
                ),
                code=None,
                request_id=self.last_request_id,
                status_code=response.status_code,
                details=None,
                retry_after=_retry_after(response),
            )

    def _graphql_headers(self, request_id: str) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._config.api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": f"aegis-controltower-python/{__version__}",
            "X-Request-ID": request_id,
        }

    def _upload_headers(
        self,
        token: str,
        request_id: str,
        content_length: int,
        content_type: str,
    ) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Content-Length": str(content_length),
            "Content-Type": content_type,
            "User-Agent": f"aegis-controltower-python/{__version__}",
            "X-Request-ID": request_id,
        }


__all__ = ["AsyncGraphQLTransport", "GraphQLTransport"]
