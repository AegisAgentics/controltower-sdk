"""Typed web search models."""

from __future__ import annotations

from pydantic import Field

from .common import NonEmptyStr, RequestModel, ResponseModel


class WebSearchResult(ResponseModel):
    """A provider-neutral web search result."""

    uri: str
    title: str
    text: str
    score: float


class WebSearchResponse(ResponseModel):
    """Response returned from a web search."""

    results: list[WebSearchResult]


class WebSearchRequest(RequestModel):
    """Validated web search arguments."""

    collection_id: NonEmptyStr = Field(alias="collectionId")
    query: NonEmptyStr = Field(max_length=4096)
    max_results: int = Field(default=5, alias="maxResults", ge=1, le=20)
