"""Public SDK namespace contract tests."""

from __future__ import annotations

import aegis_controltower as sdk


def test_public_namespace_exports_typed_clients_models_and_exceptions() -> None:
    """Keep the documented top-level public namespace stable."""
    assert {
        "ControlTower",
        "AsyncControlTower",
        "SearchType",
        "RetrievalResult",
        "Group",
        "Member",
    } <= set(sdk.__all__)
    assert not hasattr(sdk.ControlTower, "execute")
    assert not hasattr(sdk.AsyncControlTower, "execute")


def test_clients_expose_exactly_six_resource_namespaces() -> None:
    """Prevent accidental exposure of the raw HTTP transport."""
    client = object.__new__(sdk.ControlTower)
    client._transport = object()  # type: ignore[attr-defined]
    client._closed = False  # type: ignore[attr-defined]
    sdk.ControlTower.__init__(client, api_key="aegis_sdk_test")
    assert {name for name, value in vars(client).items() if not name.startswith("_")} == {
        "collections",
        "content",
        "retrieval",
        "web",
        "members",
        "groups",
    }
    client.close()
