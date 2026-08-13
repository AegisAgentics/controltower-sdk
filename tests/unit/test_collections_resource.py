from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from aegis_controltower._types import JsonValue
from aegis_controltower.models.collections import (
    Collection,
    CollectionConnection,
    CollectionStatus,
    CreateCollectionRequest,
    UpdateCollectionRequest,
)
from aegis_controltower.operations.collections import (
    COLLECTION_READINESS,
    CREATE_COLLECTION,
    GET_COLLECTION,
    LIST_COLLECTIONS,
    UPDATE_COLLECTION,
)
from aegis_controltower.resources.collections import (
    AsyncCollectionsResource,
    CollectionsResource,
)

COLLECTION = {
    "id": "collection-1",
    "name": "Engineering",
    "description": "Architecture references",
    "status": "ACTIVE",
    "futureField": "ignored",
}


class FakeTransport:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []

    def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        self.calls.append((operation_name, query, variables))
        return self.responses.pop(0)


class FakeAsyncTransport:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []

    async def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        self.calls.append((operation_name, query, variables))
        return self.responses.pop(0)


def test_collection_response_models_are_immutable_and_forward_compatible() -> None:
    collection = Collection.model_validate(COLLECTION)

    assert collection.name == "Engineering"
    assert collection.status is CollectionStatus.ACTIVE
    with pytest.raises(PydanticValidationError, match="frozen"):
        collection.name = "Changed"  # type: ignore[misc]


def test_collection_models_reject_unknown_enums_and_invalid_cursor_shape() -> None:
    with pytest.raises(PydanticValidationError):
        Collection.model_validate({**COLLECTION, "status": "UNKNOWN"})

    with pytest.raises(PydanticValidationError):
        CollectionConnection.model_validate(
            {
                "items": [COLLECTION],
                "pageInfo": {"endCursor": "cursor-only"},
                "totalCount": 1,
            }
        )


def test_collection_request_models_trim_names_and_forbid_unknown_fields() -> None:
    request = CreateCollectionRequest(name="  Engineering  ", description="References")

    assert request.name == "Engineering"
    with pytest.raises(PydanticValidationError):
        CreateCollectionRequest(name="   ")
    with pytest.raises(PydanticValidationError):
        CreateCollectionRequest(name="Engineering", organizationId="org-1")


def test_collection_methods_validate_required_ids_limits_and_real_updates() -> None:
    resource = CollectionsResource(FakeTransport([]))

    with pytest.raises(PydanticValidationError):
        resource.get("   ")
    with pytest.raises(PydanticValidationError):
        resource.list(limit=0)
    with pytest.raises(PydanticValidationError):
        UpdateCollectionRequest(id="collection-1")


def test_collection_list_uses_named_document_exact_variables_and_parses_page() -> None:
    transport = FakeTransport(
        [
            {
                "collections": {
                    "items": [COLLECTION],
                    "pageInfo": {"endCursor": "opaque-cursor", "hasNextPage": True},
                    "totalCount": 2,
                }
            }
        ]
    )

    page = CollectionsResource(transport).list(
        limit=1,
        after="opaque-start",
        status=CollectionStatus.ARCHIVED,
    )

    assert page.items == [Collection.model_validate(COLLECTION)]
    assert page.page_info.end_cursor == "opaque-cursor"
    assert page.total_count == 2
    assert transport.calls == [
        (
            "ListCollections",
            LIST_COLLECTIONS,
            {"first": 1, "after": "opaque-start", "status": "ARCHIVED"},
        )
    ]
    assert "query ListCollections" in LIST_COLLECTIONS


def test_collection_list_omits_null_cursor_and_never_accepts_organization() -> None:
    transport = FakeTransport(
        [
            {
                "collections": {
                    "items": [],
                    "pageInfo": {"endCursor": None, "hasNextPage": False},
                    "totalCount": 0,
                }
            }
        ]
    )

    page = CollectionsResource(transport).list()

    assert page.items == []
    assert transport.calls[0][2] == {"first": 50, "status": "ACTIVE"}
    assert "organization" not in inspect.signature(CollectionsResource.list).parameters


def test_collection_get_and_readiness_map_exact_operations() -> None:
    transport = FakeTransport(
        [
            {"collection": COLLECTION},
            {
                "collectionReadiness": {
                    "ready": False,
                    "requiredOperations": ["embeddings"],
                    "missingOperations": ["embeddings"],
                    "missingSecretProviderKeyIds": ["provider-key-1"],
                    "errorCodes": ["PROVIDER_BINDING_REQUIRED"],
                    "bindings": [{"operation": "embeddings"}],
                }
            },
        ]
    )
    resource = CollectionsResource(transport)

    collection = resource.get("collection-1")
    readiness = resource.readiness("collection-1", source_type="file")

    assert collection.id == "collection-1"
    assert readiness.ready is False
    assert readiness.bindings == [{"operation": "embeddings"}]
    assert transport.calls == [
        ("GetCollection", GET_COLLECTION, {"id": "collection-1"}),
        (
            "CollectionReadiness",
            COLLECTION_READINESS,
            {"collectionId": "collection-1", "sourceType": "file"},
        ),
    ]


def test_collection_readiness_forwards_optional_mime_type() -> None:
    transport = FakeTransport(
        [
            {
                "collectionReadiness": {
                    "ready": True,
                    "requiredOperations": [],
                    "missingOperations": [],
                    "missingSecretProviderKeyIds": [],
                    "errorCodes": [],
                    "bindings": [],
                }
            }
        ]
    )

    CollectionsResource(transport).readiness(
        "collection-1", source_type="file", mime_type="application/pdf"
    )

    assert transport.calls[0][2] == {
        "collectionId": "collection-1",
        "sourceType": "file",
        "mimeType": "application/pdf",
    }


def test_collection_create_and_update_validate_then_omit_null_optionals() -> None:
    transport = FakeTransport(
        [
            {"createCollection": COLLECTION},
            {"updateCollection": {**COLLECTION, "description": "Updated"}},
        ]
    )
    resource = CollectionsResource(transport)

    created = resource.create(name="  Engineering  ")
    updated = resource.update("collection-1", description="Updated")

    assert created.name == "Engineering"
    assert updated.description == "Updated"
    assert transport.calls == [
        ("CreateCollection", CREATE_COLLECTION, {"input": {"name": "Engineering"}}),
        (
            "UpdateCollection",
            UPDATE_COLLECTION,
            {"input": {"id": "collection-1", "description": "Updated"}},
        ),
    ]


def test_collection_resource_exposes_effective_release_methods_without_archive() -> None:
    public_methods = {
        name
        for name, value in inspect.getmembers(CollectionsResource, inspect.isfunction)
        if not name.startswith("_")
    }

    assert public_methods == {"list", "get", "readiness", "create", "update"}


@pytest.mark.asyncio
async def test_async_collection_resource_matches_behavior_and_signatures() -> None:
    transport = FakeAsyncTransport(
        [
            {
                "collections": {
                    "items": [COLLECTION],
                    "pageInfo": {"endCursor": None, "hasNextPage": False},
                    "totalCount": 1,
                }
            },
            {"collection": COLLECTION},
            {
                "collectionReadiness": {
                    "ready": True,
                    "requiredOperations": [],
                    "missingOperations": [],
                    "missingSecretProviderKeyIds": [],
                    "errorCodes": [],
                    "bindings": [],
                }
            },
            {"createCollection": COLLECTION},
            {"updateCollection": COLLECTION},
        ]
    )
    resource = AsyncCollectionsResource(transport)

    assert (await resource.list()).items[0].id == "collection-1"
    assert (await resource.get("collection-1")).id == "collection-1"
    assert (await resource.readiness("collection-1", source_type="text")).ready is True
    assert (await resource.create(name="Engineering")).name == "Engineering"
    assert (await resource.update("collection-1", name="Engineering")).id == "collection-1"

    for name in ("list", "get", "readiness", "create", "update"):
        sync = inspect.signature(getattr(CollectionsResource, name))
        asynchronous = inspect.signature(getattr(AsyncCollectionsResource, name))
        assert list(sync.parameters.values())[1:] == list(asynchronous.parameters.values())[1:]
