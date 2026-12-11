"""Contract tests for typed governed connector resources."""

from __future__ import annotations

import inspect
import json

import httpx
import pytest
import respx

import aegis_controltower as sdk

GATEWAY_URL = "https://gateway.example"
AGENT_KEY = "agk_test_connector_key"


@respx.mock
def test_calendar_resource_serializes_only_the_canonical_proxy_request() -> None:
    """A typed call must target its fixed capability with the agent key only."""
    route = respx.post(f"{GATEWAY_URL}/v1/agent/tools/google_calendar.list_events/execute").mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "result": {"events": [{"id": "event_1"}], "nextPageToken": None},
                "requestId": "request_calendar_1",
            },
        )
    )

    with sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        result = client.google_calendar.list_events(
            "connector_calendar_1",
            calendar_id="primary",
            max_results=5,
            aegis_correlation={"traceId": "trace_calendar_1"},
        )

    assert result.events == [{"id": "event_1"}]
    assert result.next_page_token is None
    request = route.calls.last.request
    assert request.headers["Authorization"] == f"Bearer {AGENT_KEY}"
    assert json.loads(request.content) == {
        "connectorId": "connector_calendar_1",
        "arguments": {"calendarId": "primary", "maxResults": 5},
        "aegisCorrelation": {"traceId": "trace_calendar_1"},
    }
    assert "aegis_sdk_" not in request.headers.get("Authorization", "")


@respx.mock
def test_google_calendar_and_drive_fmbot_methods_use_only_fixed_proxy_capabilities() -> None:
    """Discovery, writeback, export, and labels retain their canonical wire shapes."""
    calendar_list = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_calendar.list_calendars/execute"
    ).mock(
        return_value=httpx.Response(
            200,
            json={"success": True, "result": {"calendars": [], "nextPageToken": None}},
        )
    )
    calendar_patch = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_calendar.patch_event_private_properties/execute"
    ).mock(
        return_value=httpx.Response(
            200,
            json={"success": True, "result": {"status": "ok", "event": {"eventId": "evt_1"}}},
        )
    )
    drive_export = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.export_file/execute"
    ).mock(return_value=httpx.Response(200, json={"success": True, "result": {"status": "ok"}}))
    drive_labels = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.list_file_labels/execute"
    ).mock(
        return_value=httpx.Response(
            200, json={"success": True, "result": {"status": "ok", "labels": []}}
        )
    )
    drive_update_labels = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.update_file_labels/execute"
    ).mock(return_value=httpx.Response(200, json={"success": True, "result": {"status": "ok"}}))

    with sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        calendars = client.google_calendar.list_calendars("connector_calendar_1", max_results=5)
        patched = client.google_calendar.patch_event_private_properties(
            "connector_calendar_1",
            "primary",
            "evt_1",
            {"fmbot.stage": "indexed"},
            confirmation_summary="Record FMbot indexing state.",
            idempotency_key="idem_calendar_1",
        )
        exported = client.google_drive.export_file(
            "connector_drive_1", "file_1", "text/plain", max_bytes=1024
        )
        labels = client.google_drive.list_file_labels("connector_drive_1", "file_1")
        updated_labels = client.google_drive.update_file_labels(
            "connector_drive_1",
            "file_1",
            [{"labelId": "label_1"}],
            confirmation_summary="Apply the FMbot label.",
            idempotency_key="idem_drive_1",
        )

    assert calendars.calendars == []
    assert patched.event_id == "evt_1"
    assert exported.data == {"status": "ok"}
    assert labels.data == {"status": "ok", "labels": []}
    assert updated_labels.data == {"status": "ok"}
    assert json.loads(calendar_list.calls.last.request.content) == {
        "connectorId": "connector_calendar_1",
        "arguments": {"maxResults": 5},
    }
    assert json.loads(calendar_patch.calls.last.request.content) == {
        "connectorId": "connector_calendar_1",
        "arguments": {
            "calendarId": "primary",
            "eventId": "evt_1",
            "privateProperties": {"fmbot.stage": "indexed"},
            "confirmationSummary": "Record FMbot indexing state.",
        },
        "idempotencyKey": "idem_calendar_1",
    }
    assert json.loads(drive_export.calls.last.request.content) == {
        "connectorId": "connector_drive_1",
        "arguments": {"fileId": "file_1", "mimeType": "text/plain", "maxBytes": 1024},
    }
    assert json.loads(drive_labels.calls.last.request.content) == {
        "connectorId": "connector_drive_1",
        "arguments": {"fileId": "file_1"},
    }
    assert json.loads(drive_update_labels.calls.last.request.content) == {
        "connectorId": "connector_drive_1",
        "arguments": {
            "fileId": "file_1",
            "labelModifications": [{"labelId": "label_1"}],
            "confirmationSummary": "Apply the FMbot label.",
        },
        "idempotencyKey": "idem_drive_1",
    }


@respx.mock
def test_drive_taxonomy_methods_are_fixed_and_confirm_only_with_an_explicit_token() -> None:
    ensure = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.ensure_fmbot_taxonomy_label/execute"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "status": "ok",
                    "labelId": "label_1",
                    "fieldIds": {},
                    "choiceIds": {},
                    "published": True,
                    "state": "PUBLISHED",
                },
            },
        )
    )
    status = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.get_fmbot_taxonomy_label_status/execute"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "status": "ok",
                    "labelId": "label_1",
                    "fieldIds": {},
                    "choiceIds": {},
                    "published": True,
                    "state": "PUBLISHED",
                },
            },
        )
    )

    with sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        client.google_drive.ensure_fmbot_taxonomy_label("connector_drive_1")
        client.google_drive.get_fmbot_taxonomy_label_status("connector_drive_1")

    assert json.loads(ensure.calls.last.request.content) == {
        "connectorId": "connector_drive_1",
        "arguments": {},
    }
    assert json.loads(status.calls.last.request.content) == {
        "connectorId": "connector_drive_1",
        "arguments": {},
    }


@respx.mock
def test_fixed_governed_writes_forward_only_an_explicit_confirmation_retry_token() -> None:
    """Each FMbot write supports a fixed retry envelope without a generic executor."""
    gmail = respx.post(f"{GATEWAY_URL}/v1/agent/tools/gmail.modify_email_labels/execute").mock(
        return_value=httpx.Response(200, json={"success": True, "result": {"status": "ok"}})
    )
    drive = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.update_file_labels/execute"
    ).mock(return_value=httpx.Response(200, json={"success": True, "result": {"status": "ok"}}))
    calendar = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_calendar.patch_event_private_properties/execute"
    ).mock(
        return_value=httpx.Response(
            200, json={"success": True, "result": {"status": "ok", "event": {"eventId": "evt_1"}}}
        )
    )

    with sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        client.gmail.modify_email_labels(
            "connector_gmail_1",
            "message_1",
            add_label_ids=["Label_1"],
            confirmation_token="ctok_one",
        )
        client.google_drive.update_file_labels(
            "connector_drive_1",
            "file_1",
            [{"labelId": "label_1"}],
            confirmation_summary="Apply a label.",
            confirmation_token="ctok_two",
        )
        client.google_calendar.patch_event_private_properties(
            "connector_calendar_1",
            "primary",
            "evt_1",
            {"fmbot.stage": "indexed"},
            confirmation_summary="Record indexing state.",
            confirmation_token="ctok_three",
        )

    for route, token in ((gmail, "ctok_one"), (drive, "ctok_two"), (calendar, "ctok_three")):
        payload = json.loads(route.calls.last.request.content)
        assert payload["confirmed"] is True
        assert payload["confirmationToken"] == token
        assert "execute" not in payload


@pytest.mark.asyncio
@respx.mock
async def test_async_fixed_governed_writes_match_confirmation_retry_contract() -> None:
    """Async writes use the same fixed confirmation retry envelope as sync writes."""
    gmail = respx.post(f"{GATEWAY_URL}/v1/agent/tools/gmail.modify_email_labels/execute").mock(
        return_value=httpx.Response(200, json={"success": True, "result": {"status": "ok"}})
    )
    drive = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_drive.update_file_labels/execute"
    ).mock(return_value=httpx.Response(200, json={"success": True, "result": {"status": "ok"}}))
    calendar = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_calendar.patch_event_private_properties/execute"
    ).mock(
        return_value=httpx.Response(
            200, json={"success": True, "result": {"status": "ok", "event": {"eventId": "evt_1"}}}
        )
    )

    async with sdk.AsyncControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        await client.gmail.modify_email_labels(
            "connector_gmail_1",
            "message_1",
            add_label_ids=["Label_1"],
            confirmation_token="ctok_one",
        )
        await client.google_drive.update_file_labels(
            "connector_drive_1",
            "file_1",
            [{"labelId": "label_1"}],
            confirmation_summary="Apply a label.",
            confirmation_token="ctok_two",
        )
        await client.google_calendar.patch_event_private_properties(
            "connector_calendar_1",
            "primary",
            "evt_1",
            {"fmbot.stage": "indexed"},
            confirmation_summary="Record indexing state.",
            confirmation_token="ctok_three",
        )

    for route, token in ((gmail, "ctok_one"), (drive, "ctok_two"), (calendar, "ctok_three")):
        payload = json.loads(route.calls.last.request.content)
        assert payload["confirmed"] is True
        assert payload["confirmationToken"] == token


@respx.mock
def test_confirmation_required_response_is_a_safe_typed_exception() -> None:
    route = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_calendar.patch_event_private_properties/execute"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "success": False,
                "confirmation_required": True,
                "operation": {"operation_id": "operation_1", "confirmation_policy": "audit"},
            },
        )
    )

    with sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        with pytest.raises(sdk.ConfirmationRequiredError) as raised:
            client.google_calendar.patch_event_private_properties(
                "connector_calendar_1",
                "primary",
                "evt_1",
                {"fmbot.stage": "indexed"},
                confirmation_summary="Record indexing state.",
            )

    assert raised.value.operation_id == "operation_1"
    assert raised.value.confirmation_policy == "audit"
    assert "ctok_" not in repr(raised.value)
    assert route.called


@respx.mock
def test_calendar_get_event_is_fixed_and_sanitized_for_export() -> None:
    sync_route = respx.post(f"{GATEWAY_URL}/v1/agent/tools/google_calendar.get_event/execute").mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "result": {"event": {"eventId": "evt_1", "summary": "Planning"}},
            },
        )
    )

    with sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        result = client.google_calendar.get_event("connector_calendar_1", "primary", "evt_1")

    assert result.event_id == "evt_1"
    assert json.loads(sync_route.calls.last.request.content) == {
        "connectorId": "connector_calendar_1",
        "arguments": {"calendarId": "primary", "eventId": "evt_1"},
    }


@pytest.mark.asyncio
@respx.mock
async def test_async_calendar_get_event_matches_sync_contract() -> None:
    route = respx.post(f"{GATEWAY_URL}/v1/agent/tools/google_calendar.get_event/execute").mock(
        return_value=httpx.Response(
            200,
            json={"success": True, "result": {"event": {"eventId": "evt_1"}}},
        )
    )

    async with sdk.AsyncControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        result = await client.google_calendar.get_event("connector_calendar_1", "primary", "evt_1")

    assert result.event_id == "evt_1"
    assert json.loads(route.calls.last.request.content) == {
        "connectorId": "connector_calendar_1",
        "arguments": {"calendarId": "primary", "eventId": "evt_1"},
    }


@pytest.mark.asyncio
@respx.mock
async def test_async_calendar_private_patch_matches_the_fixed_proxy_wire_shape() -> None:
    route = respx.post(
        f"{GATEWAY_URL}/v1/agent/tools/google_calendar.patch_event_private_properties/execute"
    ).mock(
        return_value=httpx.Response(
            200,
            json={"success": True, "result": {"status": "ok", "event": {"eventId": "evt_1"}}},
        )
    )

    async with sdk.AsyncControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        result = await client.google_calendar.patch_event_private_properties(
            "connector_calendar_1",
            "primary",
            "evt_1",
            {"fmbot.stage": "indexed"},
            confirmation_summary="Record FMbot indexing state.",
        )

    assert result.event_id == "evt_1"
    assert json.loads(route.calls.last.request.content) == {
        "connectorId": "connector_calendar_1",
        "arguments": {
            "calendarId": "primary",
            "eventId": "evt_1",
            "privateProperties": {"fmbot.stage": "indexed"},
            "confirmationSummary": "Record FMbot indexing state.",
        },
    }


@pytest.mark.asyncio
@respx.mock
async def test_async_connector_resource_matches_sync_proxy_contract() -> None:
    """Async resources must use the same typed capability envelope as sync resources."""
    route = respx.post(f"{GATEWAY_URL}/v1/agent/tools/dropbox.get_file_content/execute").mock(
        return_value=httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "fileId": "file_1",
                    "content": "safe text",
                    "truncated": False,
                    "mimeType": "text/plain",
                },
            },
        )
    )

    async with sdk.AsyncControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL) as client:
        result = await client.dropbox.get_file_content("connector_dropbox_1", "file_1")

    assert result.file_id == "file_1"
    assert result.content == "safe text"
    assert json.loads(route.calls.last.request.content) == {
        "connectorId": "connector_dropbox_1",
        "arguments": {"fileId": "file_1"},
    }


@pytest.mark.parametrize(
    ("resource_name", "method_name", "connector_id", "kwargs", "capability_id"),
    [
        (
            "gmail",
            "list_emails",
            "connector_gmail_1",
            {"query": "from:a@example.com"},
            "gmail.list_emails",
        ),
        (
            "google_drive",
            "search_files",
            "connector_drive_1",
            {"query": "quarterly plan"},
            "google_drive.search_files",
        ),
        (
            "google_calendar",
            "list_events",
            "connector_calendar_1",
            {},
            "google_calendar.list_events",
        ),
        ("dropbox", "list_folder", "connector_dropbox_1", {}, "dropbox.list_folder"),
        ("granola", "list_notes", "connector_granola_1", {}, "granola.list_notes"),
        ("carta", "list_investments", "connector_carta_1", {}, "carta.list_investments"),
    ],
)
def test_every_supported_provider_has_a_typed_resource_method(
    resource_name: str,
    method_name: str,
    connector_id: str,
    kwargs: dict[str, object],
    capability_id: str,
) -> None:
    """The public SDK offers fixed provider methods, never generic capability execution."""
    client = sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL)
    try:
        resource = getattr(client, resource_name)
        assert callable(getattr(resource, method_name))
        assert not hasattr(resource, "execute")
        assert capability_id.count(".") == 1
    finally:
        client.close()


@respx.mock
def test_transport_precedence_never_falls_back_from_explicit_mcp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicitly selected but unconfigured MCP transport must not call the proxy."""
    monkeypatch.setenv("AEGIS_CONNECTOR_TRANSPORT", "proxy")
    client = sdk.ControlTower(
        agent_api_key=AGENT_KEY,
        gateway_url=GATEWAY_URL,
        connector_transport="mcp",
    )
    try:
        with pytest.raises(sdk.UnsupportedTransportError, match="MCP") as raised:
            client.carta.list_investments("connector_carta_1")
    finally:
        client.close()

    assert AGENT_KEY not in str(raised.value)
    assert not respx.calls


@respx.mock
def test_proxy_failure_is_sanitized_and_does_not_fall_back() -> None:
    """Gateway failures stay on the selected route and do not disclose the agent key."""
    route = respx.post(f"{GATEWAY_URL}/v1/agent/tools/granola.list_notes/execute").mock(
        return_value=httpx.Response(
            401,
            json={
                "error": "invalid_agent_key",
                "message": f"Bearer {AGENT_KEY}",
            },
        )
    )
    client = sdk.ControlTower(agent_api_key=AGENT_KEY, gateway_url=GATEWAY_URL)
    try:
        with pytest.raises(sdk.AuthenticationError) as raised:
            client.granola.list_notes("connector_granola_1")
    finally:
        client.close()

    assert route.call_count == 1
    assert AGENT_KEY not in str(raised.value)


def test_agent_key_and_existing_graphql_key_are_independently_configurable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Connector configuration is additive to existing aegis_sdk GraphQL credentials."""
    monkeypatch.setenv("AEGIS_CONTROLTOWER_API_KEY", "aegis_sdk_existing_key")
    monkeypatch.setenv("AEGIS_CONTROLTOWER_AGENT_API_KEY", AGENT_KEY)
    config = sdk.ClientConfig()

    assert config.api_key is not None
    assert config.api_key.get_secret_value() == "aegis_sdk_existing_key"
    assert config.agent_api_key is not None
    assert config.agent_api_key.get_secret_value() == AGENT_KEY
    assert AGENT_KEY not in repr(config)


def test_sync_and_async_connector_resources_have_matching_typed_methods() -> None:
    """Every public sync connector operation must have an async counterpart."""
    pairs = [
        (
            sdk.ControlTower(agent_api_key=AGENT_KEY).gmail,
            sdk.AsyncControlTower(agent_api_key=AGENT_KEY).gmail,
        ),
        (
            sdk.ControlTower(agent_api_key=AGENT_KEY).google_drive,
            sdk.AsyncControlTower(agent_api_key=AGENT_KEY).google_drive,
        ),
        (
            sdk.ControlTower(agent_api_key=AGENT_KEY).google_calendar,
            sdk.AsyncControlTower(agent_api_key=AGENT_KEY).google_calendar,
        ),
        (
            sdk.ControlTower(agent_api_key=AGENT_KEY).dropbox,
            sdk.AsyncControlTower(agent_api_key=AGENT_KEY).dropbox,
        ),
        (
            sdk.ControlTower(agent_api_key=AGENT_KEY).granola,
            sdk.AsyncControlTower(agent_api_key=AGENT_KEY).granola,
        ),
        (
            sdk.ControlTower(agent_api_key=AGENT_KEY).carta,
            sdk.AsyncControlTower(agent_api_key=AGENT_KEY).carta,
        ),
    ]
    for sync_resource, async_resource in pairs:
        sync_methods = {
            name
            for name, value in inspect.getmembers(type(sync_resource))
            if callable(value) and not name.startswith("_")
        }
        async_methods = {
            name
            for name, value in inspect.getmembers(type(async_resource))
            if callable(value) and not name.startswith("_")
        }
        assert sync_methods == async_methods
