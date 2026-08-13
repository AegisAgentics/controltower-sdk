from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError

from aegis_controltower._types import JsonValue
from aegis_controltower.models.retrieval import SearchType
from aegis_controltower.operations.retrieval import (
    RETRIEVE_FACTS,
    RETRIEVE_OBSERVABLES,
    RETRIEVE_SOURCES,
)
from aegis_controltower.resources.retrieval import AsyncRetrievalResource, RetrievalResource


class Transport:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []

    def execute(
        self, name: str, document: str, variables: Mapping[str, JsonValue]
    ) -> dict[str, Any]:
        self.calls.append((name, document, variables))
        return self.responses.pop(0)


class AsyncTransport(Transport):
    async def execute(
        self, name: str, document: str, variables: Mapping[str, JsonValue]
    ) -> dict[str, Any]:
        return super().execute(name, document, variables)


SOURCE = {
    "contentId": "content-1",
    "collectionId": "collection-1",
    "title": "A",
    "snippet": "B",
    "score": 0.9,
    "resourceUri": "contents://content-1",
    "evidenceUri": None,
    "sourceUri": None,
    "mimeType": "text/plain",
    "chunkId": None,
    "chunkKey": None,
    "text": "text",
    "relevance": 0.8,
    "citation": "cite",
    "pageNumber": None,
    "startTime": None,
    "endTime": None,
    "frameNumber": None,
    "metadata": {"provider": "local"},
}


def test_sources_maps_exact_document_and_typed_metadata() -> None:
    transport = Transport(
        [{"retrieveSources": {"status": "ok", "sources": [SOURCE], "warnings": []}}]
    )
    result = RetrievalResource(transport).sources(
        " evidence ", collection_ids=["collection-1"], search_type=SearchType.SEMANTIC, limit=3
    )
    assert result.sources[0].metadata == {"provider": "local"}
    assert transport.calls == [
        (
            "RetrieveSources",
            RETRIEVE_SOURCES,
            {
                "query": "evidence",
                "collectionIds": ["collection-1"],
                "searchType": "SEMANTIC",
                "limit": 3,
            },
        )
    ]


def test_observables_and_facts_map_optional_filters() -> None:
    transport = Transport(
        [
            {
                "retrieveObservables": {
                    "status": "ok",
                    "observables": [
                        {
                            "id": "o1",
                            "name": "host",
                            "type": "HOST",
                            "canonicalKey": "h",
                            "score": 1.0,
                            "sourceCount": 2,
                        }
                    ],
                    "warnings": [],
                }
            },
            {
                "retrieveFacts": {
                    "status": "ok",
                    "facts": [
                        {
                            "id": "f1",
                            "subject": "a",
                            "predicate": "is",
                            "object": "b",
                            "confidence": 0.9,
                            "contentId": "c",
                            "collectionId": "co",
                            "citation": "c",
                            "text": "a is b",
                            "category": "fact",
                            "resourceUri": "contents://c",
                            "validAt": None,
                            "invalidAt": None,
                            "mentions": [],
                            "evidence": [],
                        }
                    ],
                    "warnings": [],
                }
            },
        ]
    )
    resource = RetrievalResource(transport)
    assert (
        resource.observables("q", content_ids=["content-1"], observable_types=["HOST"])
        .observables[0]
        .id
        == "o1"
    )
    assert (
        resource.facts("q", collection_ids=["collection-1"], observable_id="o1", predicate="is")
        .facts[0]
        .id
        == "f1"
    )
    assert transport.calls[0] == (
        "RetrieveObservables",
        RETRIEVE_OBSERVABLES,
        {"query": "q", "contentIds": ["content-1"], "observableTypes": ["HOST"], "limit": 10},
    )
    assert transport.calls[1] == (
        "RetrieveFacts",
        RETRIEVE_FACTS,
        {
            "query": "q",
            "collectionIds": ["collection-1"],
            "observableId": "o1",
            "predicate": "is",
            "limit": 10,
        },
    )


def test_retrieval_validates_before_network() -> None:
    transport = Transport([])
    resource = RetrievalResource(transport)
    with pytest.raises(ValidationError):
        resource.sources(" ")
    with pytest.raises(ValidationError):
        resource.sources("x", limit=51)
    with pytest.raises(ValidationError):
        resource.sources("x", collection_ids=[" "])
    assert transport.calls == []


@pytest.mark.asyncio
async def test_async_sources_has_sync_equivalent_contract() -> None:
    transport = AsyncTransport(
        [{"retrieveSources": {"status": "ok", "sources": [], "warnings": []}}]
    )
    assert (await AsyncRetrievalResource(transport).sources("q")).sources == []
    assert transport.calls[0][0] == "RetrieveSources"
