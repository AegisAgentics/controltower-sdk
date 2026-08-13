"""Synchronous and asynchronous group directory resources."""
# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

from pydantic import BaseModel

from .._types import JsonValue
from ..exceptions import RequestError
from ..models.directory import (
    CreateGroupRequest,
    DirectoryPageRequest,
    Group,
    GroupConnection,
    GroupMemberRequest,
    IdRequest,
    UpdateGroupRequest,
)
from ..operations.directory import (
    ADD_GROUP_MEMBER,
    CREATE_GROUP,
    DELETE_GROUP,
    GROUPS,
    REMOVE_GROUP_MEMBER,
    UPDATE_GROUP,
)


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


def _value(data: Mapping[str, Any], field: str) -> Any:
    if field not in data:
        raise RequestError("ControlTower returned an incomplete GraphQL response")
    return data[field]


class GroupsResource:
    """Synchronous group management operations."""

    def __init__(
        self, transport: _SyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated group resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    def list(
        self,
        limit: int = 50,
        after: str | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> GroupConnection:
        """List visible groups.

        Args: limit: Page size from 1 through 100. after: Opaque cursor. search: Optional group filter. status: Optional status filter.
        Returns: A typed group connection.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = DirectoryPageRequest(first=limit, after=after, search=search, status=status)
        return GroupConnection.model_validate(
            _value(self._transport.execute("Groups", GROUPS, _variables(request)), "groups")
        )

    def create(self, name: str, description: str | None = None) -> Group:
        """Create an organization group.

        Args: name: Non-empty group name. description: Optional group description.
        Returns: The created group.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = CreateGroupRequest(name=name, description=description)
        return Group.model_validate(
            _value(
                self._transport.execute(
                    "CreateGroup", CREATE_GROUP, {"input": _variables(request)}
                ),
                "createGroup",
            )
        )

    def update(
        self, group_id: str, name: str | None = None, description: str | None = None
    ) -> Group:
        """Update supplied group fields.

        Args: group_id: Group identifier. name: Optional replacement name. description: Optional replacement description.
        Returns: The updated group.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = UpdateGroupRequest(id=group_id, name=name, description=description)
        return Group.model_validate(
            _value(
                self._transport.execute(
                    "UpdateGroup", UPDATE_GROUP, {"input": _variables(request)}
                ),
                "updateGroup",
            )
        )

    def delete(self, group_id: str) -> bool:
        """Delete a group.

        Args: group_id: Group identifier.
        Returns: Whether the server accepted the idempotent deletion.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = IdRequest(id=group_id)
        return bool(
            _value(
                self._transport.execute(
                    "DeleteGroup", DELETE_GROUP, {"input": _variables(request)}
                ),
                "deleteGroup",
            )
        )

    def add_member(self, group_id: str, member_user_id: str) -> bool:
        """Add a member to a group.

        Args: group_id: Group identifier. member_user_id: Active organization member identifier.
        Returns: Whether the server accepted the idempotent membership change.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = GroupMemberRequest(groupId=group_id, memberUserId=member_user_id)
        return bool(
            _value(
                self._transport.execute(
                    "AddGroupMember", ADD_GROUP_MEMBER, {"input": _variables(request)}
                ),
                "addGroupMember",
            )
        )

    def remove_member(self, group_id: str, member_user_id: str) -> bool:
        """Remove a member from a group.

        Args: group_id: Group identifier. member_user_id: Active organization member identifier.
        Returns: Whether the server accepted the idempotent membership change.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = GroupMemberRequest(groupId=group_id, memberUserId=member_user_id)
        return bool(
            _value(
                self._transport.execute(
                    "RemoveGroupMember", REMOVE_GROUP_MEMBER, {"input": _variables(request)}
                ),
                "removeGroupMember",
            )
        )


class AsyncGroupsResource:
    """Asynchronous group management operations."""

    def __init__(
        self, transport: _AsyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated asynchronous group resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    async def list(
        self,
        limit: int = 50,
        after: str | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> GroupConnection:
        """List visible groups asynchronously.

        Args: limit: Page size from 1 through 100. after: Opaque cursor. search: Optional group filter. status: Optional status filter.
        Returns: A typed group connection.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = DirectoryPageRequest(first=limit, after=after, search=search, status=status)
        return GroupConnection.model_validate(
            _value(await self._transport.execute("Groups", GROUPS, _variables(request)), "groups")
        )

    async def create(self, name: str, description: str | None = None) -> Group:
        """Create an organization group asynchronously.

        Args: name: Non-empty group name. description: Optional group description.
        Returns: The created group.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = CreateGroupRequest(name=name, description=description)
        return Group.model_validate(
            _value(
                await self._transport.execute(
                    "CreateGroup", CREATE_GROUP, {"input": _variables(request)}
                ),
                "createGroup",
            )
        )

    async def update(
        self, group_id: str, name: str | None = None, description: str | None = None
    ) -> Group:
        """Update supplied group fields asynchronously.

        Args: group_id: Group identifier. name: Optional replacement name. description: Optional replacement description.
        Returns: The updated group.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = UpdateGroupRequest(id=group_id, name=name, description=description)
        return Group.model_validate(
            _value(
                await self._transport.execute(
                    "UpdateGroup", UPDATE_GROUP, {"input": _variables(request)}
                ),
                "updateGroup",
            )
        )

    async def delete(self, group_id: str) -> bool:
        """Delete a group asynchronously.

        Args: group_id: Group identifier.
        Returns: Whether the server accepted the idempotent deletion.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = IdRequest(id=group_id)
        return bool(
            _value(
                await self._transport.execute(
                    "DeleteGroup", DELETE_GROUP, {"input": _variables(request)}
                ),
                "deleteGroup",
            )
        )

    async def add_member(self, group_id: str, member_user_id: str) -> bool:
        """Add a member to a group asynchronously.

        Args: group_id: Group identifier. member_user_id: Active organization member identifier.
        Returns: Whether the server accepted the idempotent membership change.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = GroupMemberRequest(groupId=group_id, memberUserId=member_user_id)
        return bool(
            _value(
                await self._transport.execute(
                    "AddGroupMember", ADD_GROUP_MEMBER, {"input": _variables(request)}
                ),
                "addGroupMember",
            )
        )

    async def remove_member(self, group_id: str, member_user_id: str) -> bool:
        """Remove a member from a group asynchronously.

        Args: group_id: Group identifier. member_user_id: Active organization member identifier.
        Returns: Whether the server accepted the idempotent membership change.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = GroupMemberRequest(groupId=group_id, memberUserId=member_user_id)
        return bool(
            _value(
                await self._transport.execute(
                    "RemoveGroupMember", REMOVE_GROUP_MEMBER, {"input": _variables(request)}
                ),
                "removeGroupMember",
            )
        )
