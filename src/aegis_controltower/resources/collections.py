"""Synchronous and asynchronous collection resources."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

from .._types import JsonValue
from ..exceptions import RequestError
from ..models.collections import (
    Collection,
    CollectionConnection,
    CollectionReadiness,
    CollectionReadinessRequest,
    CollectionStatus,
    CreateCollectionRequest,
    GetCollectionRequest,
    ListCollectionsRequest,
    UpdateCollectionRequest,
)
from ..operations.collections import (
    COLLECTION_READINESS,
    CREATE_COLLECTION,
    GET_COLLECTION,
    LIST_COLLECTIONS,
    UPDATE_COLLECTION,
)


class _SyncExecuteTransport(Protocol):
    """Internal structural type for synchronous GraphQL execution."""

    def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        """Execute a GraphQL document."""


class _AsyncExecuteTransport(Protocol):
    """Internal structural type for asynchronous GraphQL execution."""

    async def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        """Execute a GraphQL document."""


def _root(data: Mapping[str, Any], name: str) -> Any:
    if name not in data:
        raise RequestError("ControlTower returned an incomplete GraphQL response")
    return data[name]


def _always_open() -> None:
    return None


class CollectionsResource:
    """Synchronous operations for collections visible to the SDK principal."""

    def __init__(
        self,
        transport: _SyncExecuteTransport,
        *,
        _ensure_open: Callable[[], None] = _always_open,
    ) -> None:
        """Initialize a collection resource.

        Args:
            transport: Internal authenticated GraphQL transport.
            _ensure_open: Internal client lifecycle guard.
        """
        self._transport = transport
        self._ensure_open = _ensure_open

    def list(
        self,
        limit: int = 50,
        after: str | None = None,
        status: CollectionStatus = CollectionStatus.ACTIVE,
    ) -> CollectionConnection:
        """List a cursor page of collections.

        Args:
            limit: Maximum results from 1 through 100.
            after: Opaque cursor returned by an earlier page.
            status: Collection lifecycle state to include.

        Returns:
            A typed collection connection.

        Raises:
            pydantic.ValidationError: If an argument violates the public contract.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ListCollectionsRequest(first=limit, after=after, status=status)
        variables = cast(
            dict[str, JsonValue], request.model_dump(by_alias=True, exclude_none=True, mode="json")
        )
        data = self._transport.execute("ListCollections", LIST_COLLECTIONS, variables)
        return CollectionConnection.model_validate(_root(data, "collections"))

    def get(self, collection_id: str) -> Collection:
        """Get one visible collection.

        Args:
            collection_id: Collection identifier.

        Returns:
            The requested collection.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = GetCollectionRequest(id=collection_id)
        data = self._transport.execute("GetCollection", GET_COLLECTION, {"id": request.id})
        return Collection.model_validate(_root(data, "collection"))

    def readiness(
        self,
        collection_id: str,
        source_type: str,
        mime_type: str | None = None,
    ) -> CollectionReadiness:
        """Get provider readiness for an ingestion source.

        Args:
            collection_id: Collection identifier.
            source_type: Server-supported ingestion source type.
            mime_type: Optional MIME type for a file source.

        Returns:
            The collection readiness assessment.

        Raises:
            pydantic.ValidationError: If a required value is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = CollectionReadinessRequest(
            collectionId=collection_id,
            sourceType=source_type,
            mimeType=mime_type,
        )
        variables = cast(
            dict[str, JsonValue], request.model_dump(by_alias=True, exclude_none=True, mode="json")
        )
        data = self._transport.execute("CollectionReadiness", COLLECTION_READINESS, variables)
        return CollectionReadiness.model_validate(_root(data, "collectionReadiness"))

    def create(self, name: str, description: str | None = None) -> Collection:
        """Create a collection in the principal's organization.

        Args:
            name: Non-empty collection name; surrounding whitespace is removed.
            description: Optional collection description.

        Returns:
            The created collection.

        Raises:
            pydantic.ValidationError: If the request is invalid.
            ControlTowerError: If creation fails.
        """
        self._ensure_open()
        request = CreateCollectionRequest(name=name, description=description)
        input_value = cast(dict[str, JsonValue], request.model_dump(exclude_none=True, mode="json"))
        data = self._transport.execute(
            "CreateCollection", CREATE_COLLECTION, {"input": input_value}
        )
        return Collection.model_validate(_root(data, "createCollection"))

    def update(
        self,
        collection_id: str,
        name: str | None = None,
        description: str | None = None,
    ) -> Collection:
        """Update supplied fields on a collection.

        Args:
            collection_id: Collection identifier.
            name: Optional replacement name.
            description: Optional replacement description.

        Returns:
            The updated collection.

        Raises:
            pydantic.ValidationError: If the request has no valid change.
            ControlTowerError: If the update fails.
        """
        self._ensure_open()
        request = UpdateCollectionRequest(
            id=collection_id,
            name=name,
            description=description,
        )
        input_value = cast(dict[str, JsonValue], request.model_dump(exclude_none=True, mode="json"))
        data = self._transport.execute(
            "UpdateCollection", UPDATE_COLLECTION, {"input": input_value}
        )
        return Collection.model_validate(_root(data, "updateCollection"))


class AsyncCollectionsResource:
    """Asynchronous operations for collections visible to the SDK principal."""

    def __init__(
        self,
        transport: _AsyncExecuteTransport,
        *,
        _ensure_open: Callable[[], None] = _always_open,
    ) -> None:
        """Initialize an asynchronous collection resource.

        Args:
            transport: Internal authenticated asynchronous GraphQL transport.
            _ensure_open: Internal client lifecycle guard.
        """
        self._transport = transport
        self._ensure_open = _ensure_open

    async def list(
        self,
        limit: int = 50,
        after: str | None = None,
        status: CollectionStatus = CollectionStatus.ACTIVE,
    ) -> CollectionConnection:
        """List a cursor page of collections asynchronously.

        Args:
            limit: Maximum results from 1 through 100.
            after: Opaque cursor returned by an earlier page.
            status: Collection lifecycle state to include.

        Returns:
            A typed collection connection.

        Raises:
            pydantic.ValidationError: If an argument violates the public contract.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ListCollectionsRequest(first=limit, after=after, status=status)
        variables = cast(
            dict[str, JsonValue], request.model_dump(by_alias=True, exclude_none=True, mode="json")
        )
        data = await self._transport.execute("ListCollections", LIST_COLLECTIONS, variables)
        return CollectionConnection.model_validate(_root(data, "collections"))

    async def get(self, collection_id: str) -> Collection:
        """Get one visible collection asynchronously.

        Args:
            collection_id: Collection identifier.

        Returns:
            The requested collection.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = GetCollectionRequest(id=collection_id)
        data = await self._transport.execute("GetCollection", GET_COLLECTION, {"id": request.id})
        return Collection.model_validate(_root(data, "collection"))

    async def readiness(
        self,
        collection_id: str,
        source_type: str,
        mime_type: str | None = None,
    ) -> CollectionReadiness:
        """Get provider readiness for an ingestion source asynchronously.

        Args:
            collection_id: Collection identifier.
            source_type: Server-supported ingestion source type.
            mime_type: Optional MIME type for a file source.

        Returns:
            The collection readiness assessment.

        Raises:
            pydantic.ValidationError: If a required value is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = CollectionReadinessRequest(
            collectionId=collection_id,
            sourceType=source_type,
            mimeType=mime_type,
        )
        variables = cast(
            dict[str, JsonValue], request.model_dump(by_alias=True, exclude_none=True, mode="json")
        )
        data = await self._transport.execute("CollectionReadiness", COLLECTION_READINESS, variables)
        return CollectionReadiness.model_validate(_root(data, "collectionReadiness"))

    async def create(self, name: str, description: str | None = None) -> Collection:
        """Create a collection in the principal's organization asynchronously.

        Args:
            name: Non-empty collection name; surrounding whitespace is removed.
            description: Optional collection description.

        Returns:
            The created collection.

        Raises:
            pydantic.ValidationError: If the request is invalid.
            ControlTowerError: If creation fails.
        """
        self._ensure_open()
        request = CreateCollectionRequest(name=name, description=description)
        input_value = cast(dict[str, JsonValue], request.model_dump(exclude_none=True, mode="json"))
        data = await self._transport.execute(
            "CreateCollection", CREATE_COLLECTION, {"input": input_value}
        )
        return Collection.model_validate(_root(data, "createCollection"))

    async def update(
        self,
        collection_id: str,
        name: str | None = None,
        description: str | None = None,
    ) -> Collection:
        """Update supplied fields on a collection asynchronously.

        Args:
            collection_id: Collection identifier.
            name: Optional replacement name.
            description: Optional replacement description.

        Returns:
            The updated collection.

        Raises:
            pydantic.ValidationError: If the request has no valid change.
            ControlTowerError: If the update fails.
        """
        self._ensure_open()
        request = UpdateCollectionRequest(
            id=collection_id,
            name=name,
            description=description,
        )
        input_value = cast(dict[str, JsonValue], request.model_dump(exclude_none=True, mode="json"))
        data = await self._transport.execute(
            "UpdateCollection", UPDATE_COLLECTION, {"input": input_value}
        )
        return Collection.model_validate(_root(data, "updateCollection"))


__all__ = ["AsyncCollectionsResource", "CollectionsResource"]
