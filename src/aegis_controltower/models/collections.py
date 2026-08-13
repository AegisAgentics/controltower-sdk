"""Typed collection request and response models."""

from __future__ import annotations

from enum import Enum

from pydantic import Field, JsonValue, model_validator

from .common import NonEmptyStr, PageInfo, RequestModel, ResponseModel


class CollectionStatus(str, Enum):
    """Server-supported collection lifecycle states."""

    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class Collection(ResponseModel):
    """A collection visible to the authenticated SDK principal."""

    id: NonEmptyStr
    name: NonEmptyStr
    description: str
    status: CollectionStatus


class CollectionConnection(ResponseModel):
    """One cursor-addressable page of collections."""

    items: list[Collection]
    page_info: PageInfo = Field(alias="pageInfo")
    total_count: int = Field(alias="totalCount", ge=0)


class CollectionReadiness(ResponseModel):
    """Provider readiness needed to ingest into a collection."""

    ready: bool
    required_operations: list[str] = Field(alias="requiredOperations")
    missing_operations: list[str] = Field(alias="missingOperations")
    missing_secret_provider_key_ids: list[str] = Field(alias="missingSecretProviderKeyIds")
    error_codes: list[str] = Field(alias="errorCodes")
    bindings: list[dict[str, JsonValue]]


class ListCollectionsRequest(RequestModel):
    """Validated collection page arguments."""

    first: int = Field(default=50, ge=1, le=100)
    after: str | None = None
    status: CollectionStatus = CollectionStatus.ACTIVE


class GetCollectionRequest(RequestModel):
    """Validated collection identifier argument."""

    id: NonEmptyStr


class CollectionReadinessRequest(RequestModel):
    """Validated collection readiness arguments."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    source_type: NonEmptyStr = Field(alias="sourceType")
    mime_type: NonEmptyStr | None = Field(default=None, alias="mimeType")


class CreateCollectionRequest(RequestModel):
    """Validated collection creation input."""

    name: NonEmptyStr
    description: str | None = None


class UpdateCollectionRequest(RequestModel):
    """Validated collection update input."""

    id: NonEmptyStr
    name: NonEmptyStr | None = None
    description: str | None = None

    @model_validator(mode="after")
    def _has_change(self) -> UpdateCollectionRequest:
        if self.name is None and self.description is None:
            raise ValueError("at least one collection field must be supplied")
        return self


__all__ = [
    "Collection",
    "CollectionConnection",
    "CollectionReadiness",
    "CollectionReadinessRequest",
    "CollectionStatus",
    "CreateCollectionRequest",
    "GetCollectionRequest",
    "ListCollectionsRequest",
    "UpdateCollectionRequest",
]
