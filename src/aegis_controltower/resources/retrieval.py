"""Synchronous and asynchronous retrieval resources."""
# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol, cast

from pydantic import BaseModel

from .._types import JsonValue
from ..exceptions import RequestError
from ..models.retrieval import (
    FactsRequest,
    ObservablesRequest,
    RetrievalResult,
    SearchType,
    SourcesRequest,
)
from ..operations.retrieval import RETRIEVE_FACTS, RETRIEVE_OBSERVABLES, RETRIEVE_SOURCES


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
    return cast(
        dict[str, JsonValue], model.model_dump(by_alias=True, exclude_none=True, mode="json")
    )


def _result(data: Mapping[str, Any], name: str) -> RetrievalResult:
    if name not in data:
        raise RequestError("ControlTower returned an incomplete GraphQL response")
    return RetrievalResult.model_validate(data[name])


class RetrievalResource:
    """Synchronous typed retrieval operations.

    Args:
        transport: Internal authenticated GraphQL transport.
        _ensure_open: Internal lifecycle guard.
    """

    def __init__(
        self, transport: _SyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated retrieval resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    def sources(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        content_ids: Sequence[str] = (),
        search_type: SearchType = SearchType.HYBRID,
        limit: int = 10,
    ) -> RetrievalResult:
        """Retrieve relevant source passages.

        Args:
            query: Search text, up to 4,096 characters.
            collection_ids: Optional authorized collection scope.
            content_ids: Optional authorized content scope.
            search_type: Semantic, keyword, or hybrid strategy.
            limit: Result count from 1 through 50.

        Returns:
            A typed source retrieval result.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `client.retrieval.sources("security controls")`.
        """
        self._ensure_open()
        request = SourcesRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            contentIds=list(content_ids) or None,
            searchType=search_type,
            limit=limit,
        )
        return _result(
            self._transport.execute("RetrieveSources", RETRIEVE_SOURCES, _variables(request)),
            "retrieveSources",
        )

    def observables(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        content_ids: Sequence[str] = (),
        observable_types: Sequence[str] = (),
        limit: int = 10,
    ) -> RetrievalResult:
        """Retrieve normalized observables.

        Args:
            query: Search text, up to 4,096 characters.
            collection_ids: Optional authorized collection scope.
            content_ids: Optional authorized content scope.
            observable_types: Optional observable type filter.
            limit: Result count from 1 through 50.

        Returns:
            A typed observable retrieval result.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `client.retrieval.observables("suspicious hosts")`.
        """
        self._ensure_open()
        request = ObservablesRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            contentIds=list(content_ids) or None,
            observableTypes=list(observable_types) or None,
            limit=limit,
        )
        return _result(
            self._transport.execute(
                "RetrieveObservables", RETRIEVE_OBSERVABLES, _variables(request)
            ),
            "retrieveObservables",
        )

    def facts(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        content_ids: Sequence[str] = (),
        observable_id: str | None = None,
        predicate: str | None = None,
        limit: int = 10,
    ) -> RetrievalResult:
        """Retrieve cited facts.

        Args:
            query: Search text, up to 4,096 characters.
            collection_ids: Optional authorized collection scope.
            content_ids: Optional authorized content scope.
            observable_id: Optional observable identifier filter.
            predicate: Optional predicate filter.
            limit: Result count from 1 through 50.

        Returns:
            A typed fact retrieval result.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `client.retrieval.facts("software dependencies")`.
        """
        self._ensure_open()
        request = FactsRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            contentIds=list(content_ids) or None,
            observableId=observable_id,
            predicate=predicate,
            limit=limit,
        )
        return _result(
            self._transport.execute("RetrieveFacts", RETRIEVE_FACTS, _variables(request)),
            "retrieveFacts",
        )


class AsyncRetrievalResource:
    """Asynchronous typed retrieval operations."""

    def __init__(
        self, transport: _AsyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated asynchronous retrieval resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    async def sources(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        content_ids: Sequence[str] = (),
        search_type: SearchType = SearchType.HYBRID,
        limit: int = 10,
    ) -> RetrievalResult:
        """Retrieve relevant source passages asynchronously.

        Args:
            query: Search text, up to 4,096 characters.
            collection_ids: Optional authorized collection scope.
            content_ids: Optional authorized content scope.
            search_type: Semantic, keyword, or hybrid strategy.
            limit: Result count from 1 through 50.

        Returns:
            A typed source retrieval result.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `await client.retrieval.sources("security controls")`.
        """
        self._ensure_open()
        request = SourcesRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            contentIds=list(content_ids) or None,
            searchType=search_type,
            limit=limit,
        )
        return _result(
            await self._transport.execute("RetrieveSources", RETRIEVE_SOURCES, _variables(request)),
            "retrieveSources",
        )

    async def observables(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        content_ids: Sequence[str] = (),
        observable_types: Sequence[str] = (),
        limit: int = 10,
    ) -> RetrievalResult:
        """Retrieve normalized observables asynchronously.

        Args:
            query: Search text, up to 4,096 characters.
            collection_ids: Optional authorized collection scope.
            content_ids: Optional authorized content scope.
            observable_types: Optional observable type filter.
            limit: Result count from 1 through 50.

        Returns:
            A typed observable retrieval result.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `await client.retrieval.observables("suspicious hosts")`.
        """
        self._ensure_open()
        request = ObservablesRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            contentIds=list(content_ids) or None,
            observableTypes=list(observable_types) or None,
            limit=limit,
        )
        return _result(
            await self._transport.execute(
                "RetrieveObservables", RETRIEVE_OBSERVABLES, _variables(request)
            ),
            "retrieveObservables",
        )

    async def facts(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        content_ids: Sequence[str] = (),
        observable_id: str | None = None,
        predicate: str | None = None,
        limit: int = 10,
    ) -> RetrievalResult:
        """Retrieve cited facts asynchronously.

        Args:
            query: Search text, up to 4,096 characters.
            collection_ids: Optional authorized collection scope.
            content_ids: Optional authorized content scope.
            observable_id: Optional observable identifier filter.
            predicate: Optional predicate filter.
            limit: Result count from 1 through 50.

        Returns:
            A typed fact retrieval result.

        Raises:
            pydantic.ValidationError: If arguments are invalid.
            ControlTowerError: If the request fails.

        Examples:
            `await client.retrieval.facts("software dependencies")`.
        """
        self._ensure_open()
        request = FactsRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            contentIds=list(content_ids) or None,
            observableId=observable_id,
            predicate=predicate,
            limit=limit,
        )
        return _result(
            await self._transport.execute("RetrieveFacts", RETRIEVE_FACTS, _variables(request)),
            "retrieveFacts",
        )
