"""Synchronous and asynchronous web search resources."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

from pydantic import BaseModel

from .._types import JsonValue
from ..exceptions import RequestError
from ..models.web import WebSearchRequest, WebSearchResponse
from ..operations.web import WEB_SEARCH


class _SyncTransport(Protocol):
    def execute(
        self, operation_name: str, query: str, variables: Mapping[str, JsonValue]
    ) -> dict[str, Any]: ...


class _AsyncTransport(Protocol):
    async def execute(
        self, operation_name: str, query: str, variables: Mapping[str, JsonValue]
    ) -> dict[str, Any]: ...


def _open() -> None:
    return None


def _variables(model: BaseModel) -> dict[str, JsonValue]:
    return cast(dict[str, JsonValue], model.model_dump(by_alias=True, mode="json"))


def _response(data: Mapping[str, Any]) -> WebSearchResponse:
    if "webSearch" not in data:
        raise RequestError("ControlTower returned an incomplete GraphQL response")
    return WebSearchResponse.model_validate(data["webSearch"])


class WebResource:
    """Synchronous web search operations."""

    def __init__(
        self, transport: _SyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated web resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    def search(self, collection_id: str, query: str, max_results: int = 5) -> WebSearchResponse:
        """Search the web through a collection's configured provider.

        Args:
            collection_id: Authorized collection identifier.
            query: Search text, up to 4,096 characters.
            max_results: Result count from 1 through 20.

        Returns:
            A typed web search response.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `client.web.search("collection-id", "control evidence")`.
        """
        self._ensure_open()
        request = WebSearchRequest(collectionId=collection_id, query=query, maxResults=max_results)
        return _response(self._transport.execute("WebSearch", WEB_SEARCH, _variables(request)))


class AsyncWebResource:
    """Asynchronous web search operations."""

    def __init__(
        self, transport: _AsyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated asynchronous web resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    async def search(
        self, collection_id: str, query: str, max_results: int = 5
    ) -> WebSearchResponse:
        """Search the web through a collection's configured provider asynchronously.

        Args:
            collection_id: Authorized collection identifier.
            query: Search text, up to 4,096 characters.
            max_results: Result count from 1 through 20.

        Returns:
            A typed web search response.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `await client.web.search("collection-id", "control evidence")`.
        """
        self._ensure_open()
        request = WebSearchRequest(collectionId=collection_id, query=query, maxResults=max_results)
        return _response(
            await self._transport.execute("WebSearch", WEB_SEARCH, _variables(request))
        )
