"""Typed retrieval request and response models."""

from __future__ import annotations

from enum import Enum

from pydantic import Field, JsonValue

from .common import NonEmptyStr, RequestModel, ResponseModel


class SearchType(str, Enum):
    """Server-supported retrieval search strategies."""

    SEMANTIC = "SEMANTIC"
    KEYWORD = "KEYWORD"
    HYBRID = "HYBRID"


class RetrievalWarning(ResponseModel):
    """A non-fatal retrieval provider warning."""

    code: NonEmptyStr
    message: str


class RetrievedSource(ResponseModel):
    """A source passage returned by retrieval."""

    content_id: NonEmptyStr = Field(alias="contentId")
    collection_id: NonEmptyStr = Field(alias="collectionId")
    title: str
    snippet: str
    score: float
    resource_uri: str = Field(alias="resourceUri")
    evidence_uri: str | None = Field(alias="evidenceUri")
    source_uri: str | None = Field(alias="sourceUri")
    mime_type: str = Field(alias="mimeType")
    chunk_id: str | None = Field(alias="chunkId")
    chunk_key: str | None = Field(alias="chunkKey")
    text: str
    relevance: float
    citation: str
    page_number: int | None = Field(alias="pageNumber")
    start_time: float | None = Field(alias="startTime")
    end_time: float | None = Field(alias="endTime")
    frame_number: int | None = Field(alias="frameNumber")
    metadata: dict[str, JsonValue]


class RetrievedObservable(ResponseModel):
    """A normalized observable found by retrieval."""

    id: NonEmptyStr
    name: str
    type: str
    canonical_key: str = Field(alias="canonicalKey")
    score: float
    source_count: int = Field(alias="sourceCount", ge=0)


class RetrievedFactMention(ResponseModel):
    """An observable mention associated with a fact."""

    observable_id: str | None = Field(alias="observableId")
    name: str
    type: str
    role: str


class CitationEvidence(ResponseModel):
    """Evidence supporting a retrieved fact."""

    chunk_id: str | None = Field(alias="chunkId")
    chunk_key: str | None = Field(alias="chunkKey")
    resource_uri: str = Field(alias="resourceUri")
    quote: str
    text: str
    confidence: float
    start_offset: int | None = Field(alias="startOffset")
    end_offset: int | None = Field(alias="endOffset")
    page_number: int | None = Field(alias="pageNumber")
    start_time: float | None = Field(alias="startTime")
    end_time: float | None = Field(alias="endTime")
    frame_number: int | None = Field(alias="frameNumber")
    metadata: dict[str, JsonValue]


class RetrievedFact(ResponseModel):
    """A fact with citations returned by retrieval."""

    id: NonEmptyStr
    subject: str
    predicate: str
    object: str
    confidence: float
    content_id: NonEmptyStr = Field(alias="contentId")
    collection_id: NonEmptyStr = Field(alias="collectionId")
    citation: str
    text: str
    category: str
    resource_uri: str = Field(alias="resourceUri")
    valid_at: str | None = Field(alias="validAt")
    invalid_at: str | None = Field(alias="invalidAt")
    mentions: list[RetrievedFactMention]
    evidence: list[CitationEvidence]


class RetrievalResult(ResponseModel):
    """Retrieval response, with only the applicable result list populated."""

    status: str
    sources: list[RetrievedSource] = Field(default_factory=list)
    observables: list[RetrievedObservable] = Field(default_factory=list)
    facts: list[RetrievedFact] = Field(default_factory=list)
    warnings: list[RetrievalWarning] = Field(default_factory=list)


class RetrievalRequest(RequestModel):
    """Validated shared retrieval arguments."""

    query: NonEmptyStr = Field(max_length=4096)
    collection_ids: list[NonEmptyStr] | None = Field(
        default=None, alias="collectionIds", max_length=100
    )
    content_ids: list[NonEmptyStr] | None = Field(default=None, alias="contentIds", max_length=100)
    limit: int = Field(default=10, ge=1, le=50)


class SourcesRequest(RetrievalRequest):
    """Validated source retrieval arguments."""

    search_type: SearchType = Field(default=SearchType.HYBRID, alias="searchType")


class ObservablesRequest(RetrievalRequest):
    """Validated observable retrieval arguments."""

    observable_types: list[NonEmptyStr] | None = Field(
        default=None, alias="observableTypes", max_length=100
    )


class FactsRequest(RetrievalRequest):
    """Validated fact retrieval arguments."""

    observable_id: NonEmptyStr | None = Field(default=None, alias="observableId")
    predicate: NonEmptyStr | None = None
