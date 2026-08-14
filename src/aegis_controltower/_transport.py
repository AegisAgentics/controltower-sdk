"""Synchronous and asynchronous HTTP transports for the SDK GraphQL boundary."""

from __future__ import annotations

import asyncio
import math
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, BinaryIO

import httpx

from ._config import ClientConfig
from ._types import JsonValue
from ._version import __version__
from .exceptions import ConfigurationError, ControlTowerError, RequestError, _exception_from_error

_RETRYABLE_STATUSES = frozenset({429, 502, 503, 504})
_IDEMPOTENT_MUTATIONS = frozenset({"addGroupMember", "removeGroupMember"})
_IDEMPOTENT_INGESTION_MUTATIONS = frozenset({"ingestText", "ingestUri", "ingestFileReference"})
_CHUNK_SIZE = 64 * 1024


@dataclass(frozen=True)
class _Token:
    """One lexed GraphQL token needed for conservative retry classification."""

    kind: str
    value: str


@dataclass(frozen=True)
class _RootField:
    """A selected root field and its GraphQL variable references."""

    name: str
    input_variable: str | None


@dataclass(frozen=True)
class _Operation:
    """A named GraphQL operation parsed for retry eligibility."""

    kind: str
    name: str | None
    root_fields: tuple[_RootField, ...]
    has_fragment_selection: bool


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


def _tokens(query: str) -> tuple[_Token, ...] | None:
    tokens: list[_Token] = []
    index = 0
    while index < len(query):
        character = query[index]
        if character.isspace() or character == ",":
            index += 1
            continue
        if character == "#":
            end = query.find("\n", index)
            index = len(query) if end < 0 else end
            continue
        if query.startswith('"""', index):
            end = query.find('"""', index + 3)
            if end < 0:
                return None
            tokens.append(_Token("string", query[index : end + 3]))
            index = end + 3
            continue
        if character == '"':
            cursor = index + 1
            closed = False
            while cursor < len(query):
                if query[cursor] == "\\":
                    cursor += 2
                    continue
                if query[cursor] == '"':
                    cursor += 1
                    closed = True
                    break
                cursor += 1
            if not closed:
                return None
            tokens.append(_Token("string", query[index:cursor]))
            index = cursor
            continue
        if query.startswith("...", index):
            tokens.append(_Token("punct", "..."))
            index += 3
            continue
        if character.isalpha() or character == "_":
            end = index + 1
            while end < len(query) and (query[end].isalnum() or query[end] == "_"):
                end += 1
            tokens.append(_Token("name", query[index:end]))
            index = end
            continue
        if character in "!$():=@[]{|}&":
            tokens.append(_Token("punct", character))
            index += 1
            continue
        return None
    return tuple(tokens)


def _skip_balanced(
    tokens: tuple[_Token, ...], index: int, opening: str, closing: str
) -> int | None:
    if index >= len(tokens) or tokens[index].value != opening:
        return None
    depth = 1
    index += 1
    while index < len(tokens):
        if tokens[index].value == opening:
            depth += 1
        elif tokens[index].value == closing:
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return None


def _direct_input_variable(tokens: tuple[_Token, ...], start: int, end: int) -> str | None:
    arguments = tokens[start + 1 : end - 1]
    if len(arguments) != 4:
        return None
    argument_name, colon, variable_marker, variable_name = arguments
    if (
        argument_name.kind != "name"
        or argument_name.value != "input"
        or colon.value != ":"
        or variable_marker.value != "$"
        or variable_name.kind != "name"
    ):
        return None
    return variable_name.value


def _skip_directives(tokens: tuple[_Token, ...], index: int) -> int | None:
    while index < len(tokens) and tokens[index].value == "@":
        if index + 1 >= len(tokens) or tokens[index + 1].kind != "name":
            return None
        index += 2
        if index < len(tokens) and tokens[index].value == "(":
            skipped = _skip_balanced(tokens, index, "(", ")")
            if skipped is None:
                return None
            index = skipped
    return index


def _parse_selection(
    tokens: tuple[_Token, ...], index: int
) -> tuple[tuple[_RootField, ...], bool, int] | None:
    if index >= len(tokens) or tokens[index].value != "{":
        return None
    index += 1
    fields: list[_RootField] = []
    has_fragment_selection = False
    while index < len(tokens):
        token = tokens[index]
        if token.value == "}":
            return tuple(fields), has_fragment_selection, index + 1
        if token.value == "...":
            has_fragment_selection = True
            index += 1
            if index < len(tokens) and tokens[index].value == "on":
                index += 1
                if index >= len(tokens) or tokens[index].kind != "name":
                    return None
                index += 1
            directives = _skip_directives(tokens, index)
            if directives is None:
                return None
            index = directives
            if index < len(tokens) and tokens[index].value == "{":
                skipped = _skip_balanced(tokens, index, "{", "}")
                if skipped is None:
                    return None
                index = skipped
            continue
        if token.kind != "name":
            return None
        field_name = token.value
        index += 1
        if index < len(tokens) and tokens[index].value == ":":
            index += 1
            if index >= len(tokens) or tokens[index].kind != "name":
                return None
            field_name = tokens[index].value
            index += 1
        input_variable: str | None = None
        if index < len(tokens) and tokens[index].value == "(":
            end = _skip_balanced(tokens, index, "(", ")")
            if end is None:
                return None
            input_variable = _direct_input_variable(tokens, index, end)
            index = end
        directives = _skip_directives(tokens, index)
        if directives is None:
            return None
        index = directives
        fields.append(_RootField(field_name, input_variable))
        if index < len(tokens) and tokens[index].value == "{":
            nested_selection = _parse_selection(tokens, index)
            if nested_selection is None:
                return None
            index = nested_selection[2]
    return None


def _parse_operations(query: str) -> tuple[_Operation, ...] | None:
    tokens = _tokens(query)
    if tokens is None:
        return None
    operations: list[_Operation] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.value == "fragment":
            index += 1
            if (
                index + 1 >= len(tokens)
                or tokens[index].kind != "name"
                or tokens[index + 1].value != "on"
            ):
                return None
            index += 2
            if index >= len(tokens) or tokens[index].kind != "name":
                return None
            index += 1
            directives = _skip_directives(tokens, index)
            if directives is None:
                return None
            index = directives
            skipped = _skip_balanced(tokens, index, "{", "}")
            if skipped is None:
                return None
            index = skipped
            continue
        if token.value not in {"query", "mutation", "subscription"}:
            return None
        kind = token.value
        index += 1
        name: str | None = None
        if index < len(tokens) and tokens[index].kind == "name":
            name = tokens[index].value
            index += 1
        if index < len(tokens) and tokens[index].value == "(":
            skipped = _skip_balanced(tokens, index, "(", ")")
            if skipped is None:
                return None
            index = skipped
        directives = _skip_directives(tokens, index)
        if directives is None:
            return None
        selection = _parse_selection(tokens, directives)
        if selection is None:
            return None
        root_fields, has_fragment_selection, index = selection
        operations.append(_Operation(kind, name, root_fields, has_fragment_selection))
    return tuple(operations)


def _has_top_level_idempotency_key(value: JsonValue) -> bool:
    if not isinstance(value, Mapping):
        return False
    idempotency_key = value.get("idempotencyKey")
    return isinstance(idempotency_key, str) and bool(idempotency_key.strip())


def _may_retry(operation_name: str, query: str, variables: Mapping[str, JsonValue]) -> bool:
    operations = _parse_operations(query)
    if operations is None:
        return False
    selected = [operation for operation in operations if operation.name == operation_name]
    if len(selected) != 1:
        return False
    operation = selected[0]
    if operation.kind == "query":
        return True
    if (
        operation.kind != "mutation"
        or operation.has_fragment_selection
        or not operation.root_fields
    ):
        return False
    for field in operation.root_fields:
        if field.name in _IDEMPOTENT_MUTATIONS:
            continue
        if field.name not in _IDEMPOTENT_INGESTION_MUTATIONS:
            return False
        if field.input_variable is None or field.input_variable not in variables:
            return False
        if not _has_top_level_idempotency_key(variables[field.input_variable]):
            return False
    return True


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


def _decode_upload_response(response: httpx.Response, request_id: str) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        raise RequestError(
            "ControlTower returned a malformed upload response",
            request_id=_response_request_id(response, request_id),
            status_code=response.status_code,
        ) from None
    if not isinstance(payload, Mapping):
        raise RequestError(
            "ControlTower returned a malformed upload response",
            request_id=_response_request_id(response, request_id),
            status_code=response.status_code,
        )
    return dict(payload)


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
        self._client = client or httpx.Client(timeout=config.httpx_timeout)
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
        may_retry = _may_retry(operation_name, query, variables)
        headers = self._graphql_headers(request_id)
        payload = _request_payload(operation_name, query, variables)
        for attempt in range(1, self._config.retry_policy.total_attempts + 1):
            try:
                response = self._client.post(
                    self._config.endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self._config.httpx_timeout,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if may_retry and attempt < self._config.retry_policy.total_attempts:
                    self._sleep(self._config.retry_policy.delay_for_retry(attempt))
                    continue
                self.last_request_id = request_id
                raise RequestError(
                    "Could not connect to ControlTower", request_id=request_id
                ) from None
            except httpx.TimeoutException:
                self.last_request_id = request_id
                raise RequestError(
                    "ControlTower request timed out", request_id=request_id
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
    ) -> dict[str, Any]:
        """Stream raw file bytes to a delegated upload URL.

        Args:
            url: Delegated upload URL returned by GraphQL.
            token: Short-lived delegated upload token.
            stream: Binary stream read in bounded chunks.
            content_length: Exact byte length declared to the server.
            content_type: File MIME type.

        Returns:
            The staged-file metadata returned by the upload endpoint.

        Raises:
            ControlTowerError: If the upload request fails.
        """
        request_id = self._request_id_factory()
        try:
            response = self._client.put(
                url,
                headers=self._upload_headers(token, request_id, content_length, content_type),
                content=_iter_stream(stream),
                timeout=self._config.httpx_timeout,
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
        return _decode_upload_response(response, request_id)

    def _graphql_headers(self, request_id: str) -> dict[str, str]:
        if self._config.api_key is None:
            raise ConfigurationError("ControlTower API key is required for GraphQL operations")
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
        self._client = client or httpx.AsyncClient(timeout=config.httpx_timeout)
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
        may_retry = _may_retry(operation_name, query, variables)
        headers = self._graphql_headers(request_id)
        payload = _request_payload(operation_name, query, variables)
        for attempt in range(1, self._config.retry_policy.total_attempts + 1):
            try:
                response = await self._client.post(
                    self._config.endpoint,
                    json=payload,
                    headers=headers,
                    timeout=self._config.httpx_timeout,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if may_retry and attempt < self._config.retry_policy.total_attempts:
                    await self._sleep(self._config.retry_policy.delay_for_retry(attempt))
                    continue
                self.last_request_id = request_id
                raise RequestError(
                    "Could not connect to ControlTower", request_id=request_id
                ) from None
            except httpx.TimeoutException:
                self.last_request_id = request_id
                raise RequestError(
                    "ControlTower request timed out", request_id=request_id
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
    ) -> dict[str, Any]:
        """Stream raw file bytes to a delegated upload URL asynchronously.

        Args:
            url: Delegated upload URL returned by GraphQL.
            token: Short-lived delegated upload token.
            stream: Binary stream read in bounded chunks.
            content_length: Exact byte length declared to the server.
            content_type: File MIME type.

        Returns:
            The staged-file metadata returned by the upload endpoint.

        Raises:
            ControlTowerError: If the upload request fails.
        """
        request_id = self._request_id_factory()
        try:
            response = await self._client.put(
                url,
                headers=self._upload_headers(token, request_id, content_length, content_type),
                content=_aiter_stream(stream),
                timeout=self._config.httpx_timeout,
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
        return _decode_upload_response(response, request_id)

    def _graphql_headers(self, request_id: str) -> dict[str, str]:
        if self._config.api_key is None:
            raise ConfigurationError("ControlTower API key is required for GraphQL operations")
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
