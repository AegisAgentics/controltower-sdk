"""Public-SDK lifecycle checks against an explicitly configured local API."""

from __future__ import annotations

import pytest

from aegis_controltower import ControlTower

pytestmark = pytest.mark.integration


def test_local_sdk_lifecycle(
    client: ControlTower, unique_name: str, fixture_member_id: str | None
) -> None:
    """Exercise ingestion, retrieval, and group operations through public SDK methods only."""
    group_id: str | None = None
    try:
        collection = client.collections.create(name=unique_name, description="SDK integration test")
        content = client.content.ingest_text(
            collection.id,
            "Tenant isolation uses organization scope.",
            title="SDK integration fixture",
            wait=True,
        )
        assert client.content.is_done(content.id) is True

        sources = client.retrieval.sources(
            query="How is tenant isolation enforced?", collection_ids=[collection.id]
        )
        observables = client.retrieval.observables(
            query="How is tenant isolation enforced?", collection_ids=[collection.id]
        )
        facts = client.retrieval.facts(
            query="How is tenant isolation enforced?", collection_ids=[collection.id]
        )
        assert isinstance(sources.sources, list)
        assert isinstance(observables.observables, list)
        assert isinstance(facts.facts, list)

        group = client.groups.create(name=f"{unique_name}-group", description="SDK test group")
        group_id = group.id
        updated_group = client.groups.update(group.id, description="Updated SDK test group")
        assert updated_group.id == group.id
        if fixture_member_id is not None:
            assert client.groups.add_member(group.id, fixture_member_id) is True
            assert client.groups.remove_member(group.id, fixture_member_id) is True
    finally:
        if group_id is not None:
            assert client.groups.delete(group_id) is True


def test_local_sdk_collection_cleanup_is_explicitly_unsupported(client: ControlTower) -> None:
    """Document the release boundary without relying on a private transport escape hatch."""
    assert not hasattr(client.collections, "archive")
