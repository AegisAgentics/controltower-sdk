"""Contract tests for public SDK documentation and namespace stability."""

from __future__ import annotations

import inspect
import re
from collections.abc import Iterable
from typing import Any

import aegis_controltower as sdk
from aegis_controltower.resources.collections import AsyncCollectionsResource, CollectionsResource
from aegis_controltower.resources.content import AsyncContentResource, ContentResource
from aegis_controltower.resources.groups import AsyncGroupsResource, GroupsResource
from aegis_controltower.resources.members import AsyncMembersResource, MembersResource
from aegis_controltower.resources.retrieval import AsyncRetrievalResource, RetrievalResource
from aegis_controltower.resources.web import AsyncWebResource, WebResource

EXPECTED_PUBLIC_NAMESPACE = frozenset(
    {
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
)

_RESOURCE_PAIRS = (
    (CollectionsResource, AsyncCollectionsResource),
    (ContentResource, AsyncContentResource),
    (GroupsResource, AsyncGroupsResource),
    (MembersResource, AsyncMembersResource),
    (RetrievalResource, AsyncRetrievalResource),
    (WebResource, AsyncWebResource),
)
_EXAMPLE_METHODS = {
    (ContentResource, "ingest_text"),
    (ContentResource, "ingest_uri"),
    (ContentResource, "ingest_file"),
    (ContentResource, "wait_until_done"),
    (AsyncContentResource, "ingest_text"),
    (AsyncContentResource, "ingest_uri"),
    (AsyncContentResource, "ingest_file"),
    (AsyncContentResource, "wait_until_done"),
    (RetrievalResource, "sources"),
    (RetrievalResource, "observables"),
    (RetrievalResource, "facts"),
    (AsyncRetrievalResource, "sources"),
    (AsyncRetrievalResource, "observables"),
    (AsyncRetrievalResource, "facts"),
    (WebResource, "search"),
    (AsyncWebResource, "search"),
}


def _public_members(cls: type[Any]) -> Iterable[tuple[str, Any]]:
    for name, member in cls.__dict__.items():
        if not name.startswith("_") or name == "__init__":
            if inspect.isfunction(member) or isinstance(member, property):
                yield name, member


def _parameter_names(member: Any) -> tuple[str, ...]:
    return tuple(
        parameter.name
        for parameter in inspect.signature(member).parameters.values()
        if parameter.name not in {"self", "cls"}
        and parameter.kind not in {parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD}
    )


def _normalize(doc: str) -> str:
    normalized = doc.replace(" asynchronously", "")
    normalized = normalized.replace("AsyncControlTower", "ControlTower").replace("await ", "")
    normalized = re.sub(r"Examples:\s+.*", "Examples: <usage>", normalized, flags=re.DOTALL)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def test_public_namespace_is_frozen_to_the_intended_sdk_contract() -> None:
    """Prevent accidental additions or removals from the top-level SDK namespace."""
    assert set(sdk.__all__) == EXPECTED_PUBLIC_NAMESPACE
    exported_names = {name for name in EXPECTED_PUBLIC_NAMESPACE if hasattr(sdk, name)}
    assert exported_names == EXPECTED_PUBLIC_NAMESPACE


def test_every_public_sdk_class_member_has_complete_google_style_documentation() -> None:
    """Require useful Google-style documentation for every public SDK member."""
    classes = [getattr(sdk, name) for name in sdk.__all__ if inspect.isclass(getattr(sdk, name))]
    failures: list[str] = []
    for cls in classes:
        class_doc = inspect.getdoc(cls) or ""
        if not class_doc or not class_doc.splitlines()[0].strip().endswith("."):
            failures.append(f"{cls.__name__}: missing a descriptive summary")
        for name, member in _public_members(cls):
            doc = inspect.getdoc(member) or ""
            location = f"{cls.__name__}.{name}"
            if not doc or not doc.splitlines()[0].strip().endswith("."):
                failures.append(f"{location}: missing a descriptive summary")
                continue
            parameters = _parameter_names(member.fget if isinstance(member, property) else member)
            if parameters and "Args:" not in doc:
                failures.append(f"{location}: missing Args section")
            return_annotation = inspect.signature(
                member.fget if isinstance(member, property) else member
            ).return_annotation
            if isinstance(member, property) or return_annotation not in {
                inspect.Signature.empty,
                None,
                type(None),
                "None",
            }:
                if "Returns:" not in doc:
                    failures.append(f"{location}: missing Returns section")
            if (
                not issubclass(cls, sdk.ControlTowerError)
                and name not in {"close", "aclose"}
                and not isinstance(member, property)
                and "Raises:" not in doc
            ):
                failures.append(f"{location}: missing Raises section")
            if (cls, name) in _EXAMPLE_METHODS and "Examples:" not in doc:
                failures.append(f"{location}: missing Examples section")
    assert not failures, "\n".join(failures)


def test_sync_and_async_resource_docs_are_behaviorally_equivalent() -> None:
    """Keep paired resource method documentation equivalent across transports."""
    mismatches: list[str] = []
    for sync_class, async_class in _RESOURCE_PAIRS:
        for name, member in _public_members(sync_class):
            if name == "__init__":
                continue
            async_member = async_class.__dict__.get(name)
            if async_member is None:
                mismatches.append(f"{sync_class.__name__}.{name}: missing async counterpart")
                continue
            sync_doc = _normalize(inspect.getdoc(member) or "")
            async_doc = _normalize(inspect.getdoc(async_member) or "")
            for section in ("Args:", "Returns:", "Raises:"):
                if section not in sync_doc or section not in async_doc:
                    mismatches.append(
                        f"{sync_class.__name__}.{name}: missing {section} section in paired docs"
                    )
            if (sync_class, name) in _EXAMPLE_METHODS and "Examples:" not in sync_doc:
                mismatches.append(f"{sync_class.__name__}.{name}: missing Examples section")
            if (async_class, name) in _EXAMPLE_METHODS and "Examples:" not in async_doc:
                mismatches.append(f"{async_class.__name__}.{name}: missing Examples section")
            if sync_doc != async_doc:
                mismatches.append(f"{sync_class.__name__}.{name}: documentation differs from async")
    assert not mismatches, "\n".join(mismatches)
