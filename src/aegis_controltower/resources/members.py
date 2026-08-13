"""Synchronous and asynchronous member directory resources."""
# ruff: noqa: E501

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Protocol, cast

from pydantic import BaseModel

from .._types import JsonValue
from ..exceptions import RequestError
from ..models.directory import DirectoryPageRequest, MemberConnection
from ..operations.directory import MEMBERS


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


def _response(data: Mapping[str, Any]) -> MemberConnection:
    if "members" not in data:
        raise RequestError("ControlTower returned an incomplete GraphQL response")
    return MemberConnection.model_validate(data["members"])


class MembersResource:
    """Synchronous organization member reads."""

    def __init__(
        self, transport: _SyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated member resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    def list(
        self,
        limit: int = 50,
        after: str | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> MemberConnection:
        """List visible organization members.

        Args: limit: Page size from 1 through 100. after: Opaque cursor. search: Optional member filter. status: Optional status filter.
        Returns: A typed member connection.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = DirectoryPageRequest(first=limit, after=after, search=search, status=status)
        return _response(self._transport.execute("Members", MEMBERS, _variables(request)))


class AsyncMembersResource:
    """Asynchronous organization member reads."""

    def __init__(
        self, transport: _AsyncTransport, *, _ensure_open: Callable[[], None] = _open
    ) -> None:
        """Initialize the internal authenticated asynchronous member resource."""
        self._transport, self._ensure_open = transport, _ensure_open

    async def list(
        self,
        limit: int = 50,
        after: str | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> MemberConnection:
        """List visible organization members asynchronously.

        Args: limit: Page size from 1 through 100. after: Opaque cursor. search: Optional member filter. status: Optional status filter.
        Returns: A typed member connection.
        Raises: pydantic.ValidationError: If arguments are invalid. ControlTowerError: If the request fails.
        """
        self._ensure_open()
        request = DirectoryPageRequest(first=limit, after=after, search=search, status=status)
        return _response(await self._transport.execute("Members", MEMBERS, _variables(request)))
