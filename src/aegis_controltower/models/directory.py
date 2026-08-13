"""Typed organization directory models."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field, model_validator

from .common import NonEmptyStr, PageInfo, RequestModel, ResponseModel


class Member(ResponseModel):
    """A visible organization member summary."""

    id: NonEmptyStr
    email: str
    full_name: str = Field(alias="fullName")
    status: str


class MemberConnection(ResponseModel):
    """A cursor page of organization members."""

    items: list[Member]
    page_info: PageInfo = Field(alias="pageInfo")
    total_count: int = Field(alias="totalCount", ge=0)


class Group(ResponseModel):
    """A visible organization group summary."""

    id: NonEmptyStr
    name: NonEmptyStr
    description: str
    status: str
    member_count: int = Field(alias="memberCount", ge=0)
    created_at: datetime | None = Field(alias="createdAt")
    updated_at: datetime | None = Field(alias="updatedAt")


class GroupConnection(ResponseModel):
    """A cursor page of groups."""

    items: list[Group]
    page_info: PageInfo = Field(alias="pageInfo")
    total_count: int = Field(alias="totalCount", ge=0)


class DirectoryPageRequest(RequestModel):
    """Validated directory pagination and filter arguments."""

    first: int = Field(default=50, ge=1, le=100)
    after: str | None = None
    search: str | None = None
    status: str | None = None


class CreateGroupRequest(RequestModel):
    """Validated group creation input."""

    name: NonEmptyStr
    description: str | None = None


class UpdateGroupRequest(RequestModel):
    """Validated group update input."""

    id: NonEmptyStr
    name: NonEmptyStr | None = None
    description: str | None = None

    @model_validator(mode="after")
    def has_change(self) -> UpdateGroupRequest:
        """Require at least one mutable field."""
        if self.name is None and self.description is None:
            raise ValueError("at least one group field must be supplied")
        return self


class IdRequest(RequestModel):
    """Validated required identifier input."""

    id: NonEmptyStr


class GroupMemberRequest(RequestModel):
    """Validated group-member mutation input."""

    group_id: NonEmptyStr = Field(alias="groupId")
    member_user_id: NonEmptyStr = Field(alias="memberUserId")
