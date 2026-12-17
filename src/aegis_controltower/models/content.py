"""Typed content request and response models."""

from __future__ import annotations

import os
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, SecretStr, StringConstraints, field_validator

from .common import NonEmptyStr, PageInfo, RequestModel, ResponseModel

OptionalNonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ContentOriginal(ResponseModel):
    """Descriptor for one exact, retained original without prepared text or bytes."""

    organization_id: str = Field(alias="organizationId", min_length=1, max_length=1024)
    collection_id: str = Field(alias="collectionId", min_length=1, max_length=1024)
    content_id: str = Field(alias="contentId", min_length=1, max_length=1024)
    source_revision: str = Field(alias="sourceRevision", min_length=1, max_length=1024)
    file_name: str = Field(alias="fileName", min_length=1)
    mime_type: str = Field(alias="mimeType", min_length=1)
    size_bytes: int = Field(alias="sizeBytes", ge=0, le=2_147_483_647)
    sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class ContentOriginalRange(ResponseModel):
    """One authorized range; partial bytes do not verify the complete file digest."""

    descriptor: ContentOriginal
    offset: int = Field(ge=0)
    data: bytes
    eof: bool


class ContentSearchType(str, Enum):
    """Search strategies supported by the content API."""

    SEMANTIC = "SEMANTIC"
    KEYWORD = "KEYWORD"
    HYBRID = "HYBRID"
    METADATA = "METADATA"


class PipelineRunStatus(str, Enum):
    """Lifecycle states returned for an ingestion pipeline run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Content(ResponseModel):
    """Content metadata visible to the authenticated SDK principal."""

    id: NonEmptyStr
    collection_id: NonEmptyStr = Field(alias="collectionId")
    title: str
    status: str
    source_type: str = Field(alias="sourceType")
    source_uri: str | None = Field(alias="sourceUri")
    resource_uri: NonEmptyStr = Field(alias="resourceUri")
    best_evidence_uri: str | None = Field(alias="bestEvidenceUri")
    snippet: str
    score: float
    file_type: str | None = Field(alias="fileType")
    size: int | None = Field(default=None, ge=0)
    latest_pipeline_run_id: str | None = Field(alias="latestPipelineRunId")


class ContentConnection(ResponseModel):
    """One cursor-addressable page of content metadata."""

    items: list[Content]
    page_info: PageInfo = Field(alias="pageInfo")
    total_count: int = Field(alias="totalCount", ge=0)


class ContentResource(ResponseModel):
    """Resolved content text and resource metadata."""

    content_id: NonEmptyStr = Field(alias="contentId")
    collection_id: NonEmptyStr = Field(alias="collectionId")
    title: str
    resource_uri: NonEmptyStr = Field(alias="resourceUri")
    source_uri: str | None = Field(alias="sourceUri")
    mime_type: NonEmptyStr = Field(alias="mimeType")
    text: str
    selected_chunk_id: str | None = Field(alias="selectedChunkId")


class PipelineStageStatus(ResponseModel):
    """Status details for one pipeline stage."""

    stage: str
    status: str
    message: str
    details: dict[str, JsonValue]


class PipelineRun(ResponseModel):
    """Latest server-side ingestion pipeline run."""

    id: NonEmptyStr
    organization_id: NonEmptyStr = Field(alias="organizationId")
    collection_id: NonEmptyStr = Field(alias="collectionId")
    content_id: NonEmptyStr = Field(alias="contentId")
    attempt: int = Field(ge=1)
    status: PipelineRunStatus
    current_stage: str | None = Field(alias="currentStage")
    trace_id: str = Field(alias="traceId")
    correlation_id: str = Field(alias="correlationId")
    stage_statuses: list[PipelineStageStatus] = Field(alias="stageStatuses")


class ContentStatus(ResponseModel):
    """Current completion state for one content item."""

    content_id: NonEmptyStr = Field(alias="contentId")
    status: NonEmptyStr
    done: bool
    pipeline_run: PipelineRun | None = Field(alias="pipelineRun")


class IsContentDone(ResponseModel):
    """Successful-completion decision returned by the API."""

    result: bool


class IngestionResult(ResponseModel):
    """Accepted content-ingestion operation result."""

    accepted: Literal[True]
    code: NonEmptyStr
    message: str
    content_id: NonEmptyStr | None = Field(alias="contentId")
    pipeline_run_id: str | None = Field(alias="pipelineRunId")
    tracking: dict[str, JsonValue]


class FileUploadSession(ResponseModel):
    """Short-lived delegated session for streaming file bytes."""

    accepted: Literal[True]
    code: NonEmptyStr
    message: str
    upload_id: NonEmptyStr = Field(alias="uploadId")
    upload_url: NonEmptyStr = Field(alias="uploadUrl")
    upload_token: SecretStr = Field(alias="uploadToken", min_length=1)
    expires_at: datetime = Field(alias="expiresAt")
    method: Literal["PUT"]
    max_bytes: int = Field(alias="maxBytes", gt=0)

    @field_validator("expires_at")
    @classmethod
    def _timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expiresAt must be timezone-aware")
        return value


class UploadCompletion(ResponseModel):
    """Canonical staged-file metadata returned after a successful PUT."""

    status: NonEmptyStr
    code: NonEmptyStr
    message: str
    file_ref: NonEmptyStr = Field(alias="fileRef")
    sha256: NonEmptyStr
    size: int = Field(ge=0)
    file_name: NonEmptyStr = Field(alias="fileName")
    mime_type: NonEmptyStr = Field(alias="mimeType")


class ContentIdRequest(RequestModel):
    """Validated content identifier argument."""

    id: NonEmptyStr


class ListContentsRequest(RequestModel):
    """Validated content page arguments."""

    collection_ids: list[NonEmptyStr] | None = Field(default=None, alias="collectionIds")
    first: int = Field(default=100, ge=1, le=100)
    after: str | None = None

    @field_validator("collection_ids")
    @classmethod
    def _bounded_collection_ids(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) > 100:
            raise ValueError("collectionIds must contain at most 100 distinct values")
        return value


class SearchContentsRequest(RequestModel):
    """Validated content search arguments."""

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
    collection_ids: list[NonEmptyStr] | None = Field(default=None, alias="collectionIds")
    search_type: ContentSearchType = Field(default=ContentSearchType.HYBRID, alias="searchType")
    first: int = Field(default=100, ge=1, le=100)

    @field_validator("collection_ids")
    @classmethod
    def _bounded_collection_ids(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) > 100:
            raise ValueError("collectionIds must contain at most 100 distinct values")
        return value


class ContentResourceRequest(RequestModel):
    """Validated content-resource arguments."""

    id: NonEmptyStr
    chunk_id: NonEmptyStr | None = Field(default=None, alias="chunkId")


class IngestTextRequest(RequestModel):
    """Validated text-ingestion input."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    text: str
    title: str = ""
    idempotency_key: OptionalNonEmptyStr | None = Field(default=None, alias="idempotencyKey")
    correlation_id: OptionalNonEmptyStr | None = Field(default=None, alias="correlationId")

    @field_validator("text")
    @classmethod
    def _nonempty_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be empty")
        return value


class IngestUriRequest(RequestModel):
    """Validated URI-ingestion input."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    url: str
    name: str = ""
    idempotency_key: OptionalNonEmptyStr | None = Field(default=None, alias="idempotencyKey")
    correlation_id: OptionalNonEmptyStr | None = Field(default=None, alias="correlationId")

    @field_validator("url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        normalized = value.strip()
        parsed = urlsplit(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("url must use an absolute HTTP or HTTPS scheme")
        return normalized


class FileIngestRequest(RequestModel):
    """Validated local file-ingestion arguments."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    path: Path
    wait: bool = False
    timeout: float = Field(default=300.0, gt=0, allow_inf_nan=False)
    idempotency_key: OptionalNonEmptyStr | None = Field(default=None, alias="idempotencyKey")

    @field_validator("path")
    @classmethod
    def _readable_regular_file(cls, value: Path) -> Path:
        if not value.is_file() or not os.access(value, os.R_OK):
            raise ValueError("path must be a readable regular file")
        return value


class RequestFileUploadRequest(RequestModel):
    """Validated upload-session allocation input."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    file_name: NonEmptyStr = Field(alias="fileName")
    mime_type: NonEmptyStr = Field(alias="mimeType")
    size: int = Field(gt=0)
    sha256: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class IngestFileReferenceRequest(RequestModel):
    """Validated staged-file ingestion input."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    file_name: NonEmptyStr = Field(alias="fileName")
    file_ref: NonEmptyStr = Field(alias="fileRef")
    mime_type: NonEmptyStr = Field(alias="mimeType")
    sha256: NonEmptyStr
    size: int = Field(gt=0)
    idempotency_key: OptionalNonEmptyStr | None = Field(default=None, alias="idempotencyKey")


class RetryFailedContentRequest(RequestModel):
    """Validated failed-content retry input."""

    content_id: NonEmptyStr = Field(alias="contentId")


class WaitOptions(RequestModel):
    """Validated client-side waiting controls."""

    wait: bool = False
    timeout: float = Field(default=300.0, gt=0, allow_inf_nan=False)


class PollOptions(RequestModel):
    """Validated content-status polling controls."""

    content_id: NonEmptyStr = Field(alias="contentId")
    timeout: float = Field(default=300.0, gt=0, allow_inf_nan=False)
    poll_interval: float = Field(default=2.0, gt=0, allow_inf_nan=False, alias="pollInterval")


__all__ = [
    "Content",
    "ContentConnection",
    "ContentIdRequest",
    "ContentOriginal",
    "ContentResource",
    "ContentResourceRequest",
    "ContentSearchType",
    "ContentStatus",
    "FileIngestRequest",
    "FileUploadSession",
    "IngestFileReferenceRequest",
    "IngestTextRequest",
    "IngestUriRequest",
    "IngestionResult",
    "IsContentDone",
    "ListContentsRequest",
    "PipelineRun",
    "PipelineRunStatus",
    "PipelineStageStatus",
    "PollOptions",
    "RequestFileUploadRequest",
    "RetryFailedContentRequest",
    "SearchContentsRequest",
    "UploadCompletion",
    "WaitOptions",
]
