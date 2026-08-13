"""Shared Pydantic model configuration and pagination types."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RequestModel(BaseModel):
    """Base class for immutable request models with a closed input shape."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class ResponseModel(BaseModel):
    """Base class for immutable additive-compatible response models."""

    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)


class PageInfo(ResponseModel):
    """Opaque cursor details for a connection page."""

    end_cursor: str | None = Field(alias="endCursor")
    has_next_page: bool = Field(alias="hasNextPage")


__all__ = ["NonEmptyStr", "PageInfo", "RequestModel", "ResponseModel"]
