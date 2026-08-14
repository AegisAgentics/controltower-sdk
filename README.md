# Aegis ControlTower Python SDK

`aegis-controltower` is the typed Python client for the public Aegis ControlTower SDK API. It
provides behaviorally equivalent synchronous and asynchronous resources, GraphQL transport,
bounded retries, request IDs, cursor pagination, ingestion polling, and streaming uploads without
putting file bytes in GraphQL.

## Install and configure

The SDK supports Python 3.10 through 3.13. Install it from the approved package index or an
editable checkout:

```shell
python -m pip install aegis-controltower
# Development checkout:
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
```

Create an SDK API key in the ControlTower portal, copy it once, and keep it in a secret manager or
the environment. Never commit it, print it, put it in a URL, or use a portal OIDC token in its
place.

```shell
export AEGIS_CONTROLTOWER_API_KEY='aegis_sdk_replace_with_your_key'
export AEGIS_CONTROLTOWER_BASE_URL='https://api.example.com'  # optional when using the default
```

Explicit constructor values take precedence over `AEGIS_CONTROLTOWER_API_KEY` and
`AEGIS_CONTROLTOWER_BASE_URL`.

## Governed provider connectors

Provider resources use the agent-key gateway by default. Configure a separate agent key; it is
only sent as a bearer credential to the configured ControlTower gateway, never to a provider
runtime or a provider API.

```shell
export AEGIS_CONTROLTOWER_AGENT_API_KEY='agk_replace_with_your_agent_key'
export AEGIS_CONTROLTOWER_GATEWAY_URL='https://gateway.example.com'  # optional
```

The typed resources are `gmail`, `google_drive`, `google_calendar`, `dropbox`, `granola`, and
`carta`. They expose only fixed canonical operations rather than arbitrary provider URLs,
credentials, headers, GraphQL, or capability execution.

```python
from aegis_controltower import ControlTower

with ControlTower() as client:
    events = client.google_calendar.list_events(
        "connector_calendar_1", calendar_id="primary", max_results=20
    )
    notes = client.granola.list_notes("connector_granola_1", limit=25)
    investments = client.carta.list_investments("connector_carta_1", page_size=20)
```

Each typed operation accepts `transport="proxy" | "mcp"`. Resolution is per-operation,
resource `with_transport(...)`, client configuration, `AEGIS_CONNECTOR_TRANSPORT`, then `proxy`.
There is never a fallback between routes. Selecting MCP requires an explicit MCP adapter at client
construction; the SDK does not treat a provider endpoint or provider credential as an MCP adapter.

## Synchronous client

```python
from aegis_controltower import ControlTower, RetryPolicy

with ControlTower(timeout=30.0, retry_policy=RetryPolicy(total_attempts=3)) as client:
    collection = client.collections.create("Engineering", "Architecture knowledge")
    updated = client.collections.update(
        collection.id, description="Reviewed architecture knowledge"
    )
    page = client.collections.list(limit=50)
    same_collection = client.collections.get(updated.id)
    readiness = client.collections.readiness(same_collection.id, source_type="TEXT")
```

Collection operations are `list`, `get`, `readiness`, `create`, and `update`. This release does not
support collection archival or deletion: those lifecycle actions remain portal-only. Do not
attempt a raw transport workaround; there is no public generic GraphQL execution method.

## Asynchronous client

```python
from aegis_controltower import AsyncControlTower


async def list_collections() -> None:
    async with AsyncControlTower(timeout=(5.0, 30.0, 30.0, 5.0)) as client:
        page = await client.collections.list(limit=25)
        for collection in page.items:
            print(collection.name)
```

All public resource methods have the same names, arguments, models, validation, and server
semantics on `ControlTower` and `AsyncControlTower`; await methods on the asynchronous client.

## Ingest and inspect content

Text and URI ingestion can wait for the server-side pipeline. `wait_until_done` raises a typed
processing or polling exception for terminal failures and timeout rather than treating an accepted
ingestion as successful indexing.

```python
with ControlTower() as client:
    collection = client.collections.create("Runbooks")
    text = client.content.ingest_text(
        collection.id,
        "Rotate an API key through the portal and update the secret manager.",
        title="Key rotation",
        wait=True,
    )
    uri = client.content.ingest_uri(
        collection.id,
        "https://example.com/runbook",
        name="External runbook",
        wait=True,
    )
    assert client.content.is_done(text.id)
    content = client.content.wait_until_done(uri.id, timeout=120.0, poll_interval=1.0)
    print(client.content.resource(content.id).text)
```

File ingestion streams bytes to a short-lived delegated upload URL. The SDK computes the digest,
does not buffer the entire file, and never exposes the upload token in exception text.

```python
from pathlib import Path

with ControlTower() as client:
    result = client.content.ingest_file(
        collection_id="collection-id",
        path=Path("incident-report.pdf"),
        wait=True,
    )
```

Use `content.list(collection_ids=[...], limit=100, after=cursor)` for a cursor page and pass the
opaque `page_info.end_cursor` unchanged to the next request. `content.search` supports bounded
semantic, keyword, hybrid, and metadata searches. Ingestion retries are safe only when callers use
a stable `idempotency_key` for the same payload.

## Retrieval and web search

```python
from aegis_controltower.models import SearchType

with ControlTower() as client:
    sources = client.retrieval.sources(
        "How is tenant isolation enforced?",
        collection_ids=["collection-id"],
        search_type=SearchType.HYBRID,
        limit=10,
    )
    observables = client.retrieval.observables(
        "Find suspicious hosts", collection_ids=["collection-id"], observable_types=["host"]
    )
    facts = client.retrieval.facts(
        "Which controls protect tenant data?", collection_ids=["collection-id"]
    )
    web = client.web.search("collection-id", "ControlTower tenant isolation", max_results=5)
```

Retrieval and web providers are deployment-configured. A missing or unavailable provider raises a
typed `ServerError` with its safe server code; it is not an empty successful result.

## Members and groups

```python
with ControlTower() as client:
    members = client.members.list(search="alex", status="ACTIVE")
    group = client.groups.create("Incident responders", "On-call responders")
    try:
        client.groups.add_member(group.id, members.items[0].id)
        client.groups.update(group.id, description="Primary incident responders")
        client.groups.remove_member(group.id, members.items[0].id)
    finally:
        client.groups.delete(group.id)
```

`members.list` and `groups.list` use the same bounded cursor pagination as collections. Group
membership changes and deletion are real API operations and require the authenticated key's
organization authorization.

## Errors, retries, and timeouts

All failures inherit from `ControlTowerError`. Use specific types such as `AuthenticationError`,
`PermissionDeniedError`, `NotFoundError`, `ValidationError`, `RateLimitError`, `ServerError`,
`ContentProcessingError`, and `PollingTimeoutError`. Errors carry safe `code`, `request_id`, and
`status_code` metadata. API keys, Authorization values, and upload tokens are redacted from errors
and object representations.

The transport retries connection failures and 429, 502, 503, and 504 responses with bounded
backoff, honoring `Retry-After`. It does not replay arbitrary mutations. Give text, URI, and file
ingestion a caller-stable `idempotency_key` before relying on automatic retry behavior.

## Executable examples and opt-in integration test

`examples/ingest_and_retrieve.py` and `examples/manage_group.py` use only environment-provided
credentials and public SDK methods. Run either only against a deployment you are authorized to
modify.

The live lifecycle test is deliberately opt-in and requires real API dependencies, object storage,
OpenFGA, Redis, and configured retrieval providers. It is skipped unless both variables are set:

```shell
AEGIS_SDK_TEST_API_KEY='aegis_sdk_…' \
AEGIS_CONTROLTOWER_BASE_URL='http://localhost:8000' \
pytest tests/integration/test_local_api_lifecycle.py -v
```

Set `AEGIS_SDK_TEST_MEMBER_USER_ID` to include group add/remove coverage. The test can delete its
test group, but intentionally cannot archive its test collection because this SDK release does not
support archive operations. Use a disposable organization or clean test collections through the
authorized portal workflow.

## Development and release verification

```shell
pytest -q
ruff check .
ruff format --check .
mypy src
python -m build
python -m twine check dist/*
```

The GitHub release workflow validates Python 3.10–3.13, builds distributions, checks them with
Twine, and generates build provenance. Publishing is possible only for a `v*` tag through the
repository's approval-gated `pypi` environment and PyPI trusted publishing—there is no long-lived
PyPI token in this repository. `workflow_dispatch` verifies a build without publishing.
