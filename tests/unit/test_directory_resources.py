from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError

from aegis_controltower._types import JsonValue
from aegis_controltower.operations.directory import (
    ADD_GROUP_MEMBER,
    CREATE_GROUP,
    DELETE_GROUP,
    GROUPS,
    MEMBERS,
    REMOVE_GROUP_MEMBER,
    UPDATE_GROUP,
)
from aegis_controltower.resources.groups import AsyncGroupsResource, GroupsResource
from aegis_controltower.resources.members import MembersResource

MEMBER = {"id": "user-1", "email": "a@example.test", "fullName": "Ada", "status": "ACTIVE"}
GROUP = {
    "id": "group-1",
    "name": "Engineering",
    "description": "",
    "status": "ACTIVE",
    "memberCount": 1,
    "createdAt": None,
    "updatedAt": None,
}
PAGE = {"items": [GROUP], "pageInfo": {"endCursor": None, "hasNextPage": False}, "totalCount": 1}


class Transport:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []

    def execute(self, n: str, d: str, v: Mapping[str, JsonValue]) -> dict[str, Any]:
        self.calls.append((n, d, v))
        return self.responses.pop(0)


class AsyncTransport(Transport):
    async def execute(self, n: str, d: str, v: Mapping[str, JsonValue]) -> dict[str, Any]:
        return super().execute(n, d, v)


def test_members_and_groups_pages_use_exact_variables() -> None:
    transport = Transport([{"members": {**PAGE, "items": [MEMBER]}}, {"groups": PAGE}])
    assert (
        MembersResource(transport).list(limit=1, search="Ada", status="ACTIVE").items[0].full_name
        == "Ada"
    )
    assert (
        GroupsResource(transport).list(limit=1, search="Eng", status="ACTIVE").items[0].member_count
        == 1
    )
    assert transport.calls == [
        ("Members", MEMBERS, {"first": 1, "search": "Ada", "status": "ACTIVE"}),
        ("Groups", GROUPS, {"first": 1, "search": "Eng", "status": "ACTIVE"}),
    ]


def test_group_mutations_map_typed_inputs_and_boolean_outcomes() -> None:
    transport = Transport(
        [
            {"createGroup": GROUP},
            {"updateGroup": GROUP},
            {"deleteGroup": True},
            {"addGroupMember": True},
            {"removeGroupMember": True},
        ]
    )
    groups = GroupsResource(transport)
    assert groups.create(" Engineering ").id == "group-1"
    assert groups.update("group-1", description="d").id == "group-1"
    assert (
        groups.delete("group-1")
        and groups.add_member("group-1", "user-1")
        and groups.remove_member("group-1", "user-1")
    )
    assert transport.calls == [
        ("CreateGroup", CREATE_GROUP, {"input": {"name": "Engineering"}}),
        ("UpdateGroup", UPDATE_GROUP, {"input": {"id": "group-1", "description": "d"}}),
        ("DeleteGroup", DELETE_GROUP, {"input": {"id": "group-1"}}),
        (
            "AddGroupMember",
            ADD_GROUP_MEMBER,
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
        ),
        (
            "RemoveGroupMember",
            REMOVE_GROUP_MEMBER,
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
        ),
    ]


def test_group_validation_prevents_requests() -> None:
    transport = Transport([])
    groups = GroupsResource(transport)
    with pytest.raises(ValidationError):
        groups.create(" ")
    with pytest.raises(ValidationError):
        groups.update("group-1")
    with pytest.raises(ValidationError):
        groups.add_member(" ", "user-1")
    assert transport.calls == []


@pytest.mark.asyncio
async def test_async_groups_has_sync_equivalent_mutations() -> None:
    transport = AsyncTransport([{"deleteGroup": True}])
    assert await AsyncGroupsResource(transport).delete("group-1") is True
    assert transport.calls[0][0] == "DeleteGroup"
