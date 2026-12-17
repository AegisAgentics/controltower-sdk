"""Narrow transports for governed connector capabilities."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal, Protocol

import httpx

from ._config import ClientConfig
from ._types import JsonValue
from ._version import __version__
from .exceptions import (
    AuthenticationError,
    ConfigurationError,
    ConfirmationRequiredError,
    RequestError,
    UnsupportedTransportError,
)

ConnectorTransportMode = Literal["proxy", "mcp"]


class _McpTransport(Protocol):
    """Internal contract for an explicitly configured MCP adapter."""

    def execute(
        self,
        capability_id: str,
        connector_id: str,
        arguments: Mapping[str, JsonValue],
        *,
        idempotency_key: str | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> Mapping[str, Any]: ...


class _AsyncMcpTransport(Protocol):
    """Internal async contract for an explicitly configured MCP adapter."""

    async def execute(
        self,
        capability_id: str,
        connector_id: str,
        arguments: Mapping[str, JsonValue],
        *,
        idempotency_key: str | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> Mapping[str, Any]: ...


def _body(
    connector_id: str | None,
    arguments: Mapping[str, JsonValue],
    idempotency_key: str | None,
    aegis_correlation: Mapping[str, JsonValue] | None,
    confirmation_token: str | None,
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = {"arguments": dict(arguments)}
    if connector_id is not None:
        payload["connectorId"] = connector_id
    if idempotency_key is not None:
        payload["idempotencyKey"] = idempotency_key
    if aegis_correlation is not None:
        payload["aegisCorrelation"] = dict(aegis_correlation)
    if confirmation_token is not None:
        payload["confirmed"] = True
        payload["confirmationToken"] = confirmation_token
    return payload


def _decode_proxy_response(
    response: httpx.Response, request_id: str, body: bytearray | None = None
) -> dict[str, Any]:
    try:
        payload = response.json() if body is None else json.loads(body)
    except (ValueError, RecursionError) as error:
        if body is None and isinstance(error, RecursionError):
            raise
        raise RequestError(
            "ControlTower connector gateway returned a malformed response",
            request_id=request_id,
            status_code=response.status_code,
        ) from None
    if not isinstance(payload, Mapping):
        raise RequestError(
            "ControlTower connector gateway returned a malformed response",
            request_id=request_id,
            status_code=response.status_code,
        )
    response_request_id = payload.get("requestId")
    safe_request_id = response_request_id if isinstance(response_request_id, str) else request_id
    code = payload.get("code")
    if response.status_code in {401, 403} or code == "ORIGINAL_AUTH_REQUIRED":
        raise AuthenticationError(
            "ControlTower connector authentication was denied",
            code=code if isinstance(code, str) else None,
            request_id=safe_request_id,
            status_code=response.status_code,
        )
    if payload.get("confirmation_required") is True:
        operation = payload.get("operation")
        operation_id = operation.get("operation_id") if isinstance(operation, Mapping) else None
        confirmation_policy = (
            operation.get("confirmation_policy") if isinstance(operation, Mapping) else None
        )
        raise ConfirmationRequiredError(
            "ControlTower connector operation requires confirmation",
            code="CONFIRMATION_REQUIRED",
            request_id=safe_request_id,
            status_code=response.status_code,
            operation_id=operation_id if isinstance(operation_id, str) else None,
            confirmation_policy=(
                confirmation_policy if isinstance(confirmation_policy, str) else None
            ),
        )
    if not response.is_success or payload.get("success") is not True:
        raise RequestError(
            "ControlTower connector request was rejected"
            if response.status_code < 500
            else "ControlTower connector gateway is unavailable",
            code=code if isinstance(code, str) else None,
            request_id=safe_request_id,
            status_code=response.status_code,
        )
    result = payload.get("result")
    if not isinstance(result, Mapping):
        raise RequestError(
            "ControlTower connector gateway returned an incomplete response",
            request_id=safe_request_id,
            status_code=response.status_code,
        )
    return dict(result)


def _proxy_request(
    config: ClientConfig, capability_id: str
) -> tuple[str, dict[str, str]]:
    if config.agent_api_key is None:
        raise ConfigurationError("ControlTower agent API key is required for proxy transport")
    return (
        f"{config.connector_gateway_endpoint}/v1/agent/tools/{capability_id}/execute",
        {
            "Accept": "application/json",
            "Authorization": f"Bearer {config.agent_api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": f"aegis-controltower-python/{__version__}",
        },
    )


def _require_identity_response(response: httpx.Response, request_id: str) -> None:
    if response.headers.get("content-encoding", "identity").strip().casefold() == "identity":
        return
    if response.status_code in {401, 403}:
        raise AuthenticationError(
            "ControlTower connector authentication was denied",
            request_id=request_id,
            status_code=response.status_code,
        )
    raise RequestError(
        "ControlTower connector gateway returned an unsupported response encoding",
        request_id=request_id,
        status_code=response.status_code,
    )


def _append_response_chunk(
    body: bytearray, chunk: bytes, max_response_bytes: int, request_id: str
) -> None:
    if len(body) + len(chunk) > max_response_bytes:
        raise RequestError(
            "ControlTower gateway response exceeded its bound", request_id=request_id
        )
    body.extend(chunk)


class ConnectorDispatcher:
    """Select one configured connector route without fallback."""

    def __init__(
        self,
        config: ClientConfig,
        *,
        mcp_transport: _McpTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._config = config
        self._mcp_transport = mcp_transport
        self._client = client or httpx.Client(timeout=config.httpx_timeout)

    def close(self) -> None:
        """Close the owned proxy HTTP client."""
        self._client.close()

    def execute(
        self,
        capability_id: str,
        connector_id: str,
        arguments: Mapping[str, JsonValue],
        *,
        transport: ConnectorTransportMode | None = None,
        idempotency_key: str | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Execute one fixed capability on exactly the selected route."""
        selected = transport or self._config.connector_transport
        if selected == "mcp":
            if confirmation_token is not None:
                raise UnsupportedTransportError(
                    "Confirmation retries require the configured gateway proxy transport"
                )
            if self._mcp_transport is None:
                raise UnsupportedTransportError(
                    f"MCP transport is not configured for {capability_id}"
                )
            return dict(
                self._mcp_transport.execute(
                    capability_id,
                    connector_id,
                    arguments,
                    idempotency_key=idempotency_key,
                    aegis_correlation=aegis_correlation,
                )
            )
        return self.execute_proxy(
            capability_id,
            _body(connector_id, arguments, idempotency_key, aegis_correlation, confirmation_token),
        )

    def execute_proxy(
        self,
        capability_id: str,
        body: dict[str, JsonValue],
        *,
        max_response_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Use the existing agent HTTP route with the supplied request envelope."""
        url, headers = _proxy_request(self._config, capability_id)
        request_id = "connector-sdk"
        try:
            if max_response_bytes is not None:
                with self._client.stream(
                    "POST",
                    url,
                    json=body,
                    headers={**headers, "Accept-Encoding": "identity"},
                    timeout=self._config.httpx_timeout,
                ) as response:
                    _require_identity_response(response, request_id)
                    response_body = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        _append_response_chunk(
                            response_body, chunk, max_response_bytes, request_id
                        )
                    return _decode_proxy_response(response, request_id, response_body)
            response = self._client.post(
                url, json=body, headers=headers, timeout=self._config.httpx_timeout
            )
        except httpx.TimeoutException:
            raise RequestError(
                "ControlTower connector request timed out", request_id=request_id
            ) from None
        except httpx.RequestError:
            raise RequestError(
                "ControlTower connector request failed", request_id=request_id
            ) from None
        return _decode_proxy_response(response, request_id)


class AsyncConnectorDispatcher:
    """Async selector for one configured connector route without fallback."""

    def __init__(
        self,
        config: ClientConfig,
        *,
        mcp_transport: _AsyncMcpTransport | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._mcp_transport = mcp_transport
        self._client = client or httpx.AsyncClient(timeout=config.httpx_timeout)

    async def aclose(self) -> None:
        """Close the owned async proxy HTTP client."""
        await self._client.aclose()

    async def execute(
        self,
        capability_id: str,
        connector_id: str,
        arguments: Mapping[str, JsonValue],
        *,
        transport: ConnectorTransportMode | None = None,
        idempotency_key: str | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        """Execute one fixed capability on exactly the selected route."""
        selected = transport or self._config.connector_transport
        if selected == "mcp":
            if confirmation_token is not None:
                raise UnsupportedTransportError(
                    "Confirmation retries require the configured gateway proxy transport"
                )
            if self._mcp_transport is None:
                raise UnsupportedTransportError(
                    f"MCP transport is not configured for {capability_id}"
                )
            return dict(
                await self._mcp_transport.execute(
                    capability_id,
                    connector_id,
                    arguments,
                    idempotency_key=idempotency_key,
                    aegis_correlation=aegis_correlation,
                )
            )
        return await self.execute_proxy(
            capability_id,
            _body(connector_id, arguments, idempotency_key, aegis_correlation, confirmation_token),
        )

    async def execute_proxy(
        self,
        capability_id: str,
        body: dict[str, JsonValue],
        *,
        max_response_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Use the existing agent HTTP route with the supplied request envelope."""
        url, headers = _proxy_request(self._config, capability_id)
        request_id = "connector-sdk"
        try:
            if max_response_bytes is not None:
                async with self._client.stream(
                    "POST",
                    url,
                    json=body,
                    headers={**headers, "Accept-Encoding": "identity"},
                    timeout=self._config.httpx_timeout,
                ) as response:
                    _require_identity_response(response, request_id)
                    response_body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        _append_response_chunk(
                            response_body, chunk, max_response_bytes, request_id
                        )
                    return _decode_proxy_response(response, request_id, response_body)
            response = await self._client.post(
                url, json=body, headers=headers, timeout=self._config.httpx_timeout
            )
        except httpx.TimeoutException:
            raise RequestError(
                "ControlTower connector request timed out", request_id=request_id
            ) from None
        except httpx.RequestError:
            raise RequestError(
                "ControlTower connector request failed", request_id=request_id
            ) from None
        return _decode_proxy_response(response, request_id)


__all__ = ["AsyncConnectorDispatcher", "ConnectorDispatcher", "ConnectorTransportMode"]
