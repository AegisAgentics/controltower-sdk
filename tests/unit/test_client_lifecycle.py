from __future__ import annotations

import inspect
from collections.abc import Mapping
from typing import Any, BinaryIO

import pytest

import aegis_controltower
from aegis_controltower import AsyncControlTower, ControlTower
from aegis_controltower._types import JsonValue
from aegis_controltower.exceptions import RequestError
from aegis_controltower.resources.collections import CollectionsResource
from aegis_controltower.resources.content import AsyncContentResource, ContentResource


class ClosableTransport:
    def __init__(self) -> None:
        self.close_calls = 0
        self.execute_calls = 0

    def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        self.execute_calls += 1
        return {
            "collections": {
                "items": [],
                "pageInfo": {"endCursor": None, "hasNextPage": False},
                "totalCount": 0,
            }
        }

    def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> dict[str, Any]:
        raise AssertionError("upload is not expected")

    def close(self) -> None:
        self.close_calls += 1


class AsyncClosableTransport:
    def __init__(self) -> None:
        self.close_calls = 0
        self.execute_calls = 0

    async def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        self.execute_calls += 1
        return {
            "collections": {
                "items": [],
                "pageInfo": {"endCursor": None, "hasNextPage": False},
                "totalCount": 0,
            }
        }

    async def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> dict[str, Any]:
        raise AssertionError("upload is not expected")

    async def aclose(self) -> None:
        self.close_calls += 1


def sync_client(
    monkeypatch: pytest.MonkeyPatch,
    transport: ClosableTransport,
) -> ControlTower:
    monkeypatch.setattr("aegis_controltower.client.GraphQLTransport", lambda config: transport)
    return ControlTower(api_key="aegis_sdk_lifecycle_test")


def async_client(
    monkeypatch: pytest.MonkeyPatch,
    transport: AsyncClosableTransport,
) -> AsyncControlTower:
    monkeypatch.setattr(
        "aegis_controltower.async_client.AsyncGraphQLTransport", lambda config: transport
    )
    return AsyncControlTower(api_key="aegis_sdk_lifecycle_test")


def test_client_constructors_expose_only_documented_configuration() -> None:
    expected = [
        "self",
        "api_key",
        "agent_api_key",
        "base_url",
        "gateway_url",
        "connector_transport",
        "mcp_transport",
        "timeout",
        "retry_policy",
    ]

    assert list(inspect.signature(ControlTower.__init__).parameters) == expected
    assert list(inspect.signature(AsyncControlTower.__init__).parameters) == expected


def test_sync_client_constructs_resources_once_closes_and_rejects_post_close_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = ClosableTransport()
    client = sync_client(monkeypatch, transport)

    assert client.collections is client.collections
    assert client.content is client.content
    assert not hasattr(client, "execute")
    assert not hasattr(client, "raw")
    assert not hasattr(client, "transport")
    assert client.collections.list().items == []

    client.close()
    client.close()

    assert transport.close_calls == 1
    with pytest.raises(RequestError, match="closed"):
        client.collections.list()
    assert transport.execute_calls == 1


def test_sync_client_context_manager_closes_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = ClosableTransport()

    with sync_client(monkeypatch, transport) as client:
        assert client.collections.list().items == []

    assert transport.close_calls == 1


@pytest.mark.asyncio
async def test_async_client_constructs_resources_once_closes_and_rejects_post_close_use(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = AsyncClosableTransport()

    async with async_client(monkeypatch, transport) as client:
        assert client.collections is client.collections
        assert client.content is client.content
        assert (await client.collections.list()).items == []

    assert transport.close_calls == 1
    with pytest.raises(RequestError, match="closed"):
        await client.collections.list()
    assert transport.execute_calls == 1


def test_public_root_omits_raw_transports_and_archive_contract() -> None:
    assert "GraphQLTransport" not in aegis_controltower.__all__
    assert "AsyncGraphQLTransport" not in aegis_controltower.__all__
    assert not hasattr(aegis_controltower, "GraphQLTransport")
    assert not hasattr(aegis_controltower, "AsyncGraphQLTransport")
    assert "archive" not in {
        name
        for name, method in inspect.getmembers(CollectionsResource, inspect.isfunction)
        if not name.startswith("_")
    }


def test_primary_ingestion_docstrings_publish_complete_safe_usage_contract() -> None:
    for resource_type in (
        ContentResource,
        AsyncContentResource,
    ):
        for name in ("ingest_text", "ingest_uri", "ingest_file", "wait_until_done"):
            docstring = inspect.getdoc(getattr(resource_type, name)) or ""
            assert "Args:" in docstring
            assert "Returns:" in docstring
            assert "Raises:" in docstring
            assert "Examples:" in docstring
            assert "aegis_sdk_" not in docstring
