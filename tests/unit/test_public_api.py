"""Public SDK namespace contract tests."""

from __future__ import annotations

import aegis_controltower as sdk

EXPECTED_PUBLIC_NAMESPACE = {
    "AuthenticationError",
    "AsyncControlTower",
    "ClientConfig",
    "Collection",
    "CollectionConnection",
    "CollectionReadiness",
    "CollectionStatus",
    "CalendarEvent",
    "CalendarEventsPage",
    "CartaInvestmentsPage",
    "ConnectorResult",
    "ConfigurationError",
    "ConfirmationRequiredError",
    "Content",
    "ContentConnection",
    "ContentProcessingError",
    "ContentOriginal",
    "ContentOriginalRange",
    "ContentResource",
    "ContentSearchType",
    "ContentStatus",
    "DropboxFileContent",
    "DropboxFolderPage",
    "ControlTower",
    "ControlTowerError",
    "Group",
    "GroupConnection",
    "GranolaNote",
    "GranolaNotesPage",
    "JsonValue",
    "Member",
    "MemberConnection",
    "NotFoundError",
    "PageInfo",
    "PermissionDeniedError",
    "PipelineRun",
    "PipelineRunStatus",
    "PipelineStageStatus",
    "PollingTimeoutError",
    "RateLimitError",
    "RequestError",
    "RetryPolicy",
    "RetrievalResult",
    "SearchType",
    "ServerError",
    "UnsupportedTransportError",
    "ValidationError",
    "WebSearchResponse",
    "WebSearchResult",
    "__version__",
}


def test_public_namespace_exports_exactly_the_typed_sdk_contract() -> None:
    """Keep the documented top-level public namespace stable."""
    assert set(sdk.__all__) == EXPECTED_PUBLIC_NAMESPACE
    assert not hasattr(sdk.ControlTower, "execute")
    assert not hasattr(sdk.AsyncControlTower, "execute")


def test_clients_expose_only_documented_typed_resource_namespaces() -> None:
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
        "gmail",
        "google_drive",
        "google_calendar",
        "dropbox",
        "granola",
        "carta",
    }
    client.close()
