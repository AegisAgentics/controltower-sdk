"""Opt-in fixtures for tests that exercise a real ControlTower deployment."""

from __future__ import annotations

import os
import uuid

import pytest

from aegis_controltower import ControlTower


@pytest.fixture(scope="session")
def client() -> ControlTower:
    """Return a live public SDK client when its explicit prerequisites exist."""
    api_key = os.environ.get("AEGIS_SDK_TEST_API_KEY")
    base_url = os.environ.get("AEGIS_CONTROLTOWER_BASE_URL")
    missing = [
        name
        for name, value in (
            ("AEGIS_SDK_TEST_API_KEY", api_key),
            ("AEGIS_CONTROLTOWER_BASE_URL", base_url),
        )
        if not value
    ]
    if missing:
        pytest.skip(
            "requires a live ControlTower deployment and " + ", ".join(missing),
            allow_module_level=False,
        )
    with ControlTower(api_key=api_key, base_url=base_url) as sdk_client:
        yield sdk_client


@pytest.fixture
def unique_name() -> str:
    """Produce an isolated, traceable resource name for a live test."""
    return f"sdk-integration-{uuid.uuid4().hex}"


@pytest.fixture
def fixture_member_id() -> str | None:
    """Return a member configured for opt-in group membership coverage."""
    return os.environ.get("AEGIS_SDK_TEST_MEMBER_USER_ID")
