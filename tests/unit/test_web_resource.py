from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError

from aegis_controltower._types import JsonValue
from aegis_controltower.operations.web import WEB_SEARCH
from aegis_controltower.resources.web import AsyncWebResource, WebResource


class Transport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []

    def execute(
        self, name: str, document: str, variables: Mapping[str, JsonValue]
    ) -> dict[str, Any]:
        self.calls.append((name, document, variables))
        return {
            "webSearch": {
                "results": [
                    {
                        "uri": "https://example.test",
                        "title": "Result",
                        "text": "Snippet",
                        "score": 0.7,
                    }
                ]
            }
        }


class AsyncTransport(Transport):
    async def execute(
        self, name: str, document: str, variables: Mapping[str, JsonValue]
    ) -> dict[str, Any]:
        return super().execute(name, document, variables)


def test_search_maps_real_web_search_contract() -> None:
    transport = Transport()
    result = WebResource(transport).search("collection-1", " evidence ", max_results=2)
    assert result.results[0].uri == "https://example.test"
    assert transport.calls == [
        (
            "WebSearch",
            WEB_SEARCH,
            {"collectionId": "collection-1", "query": "evidence", "maxResults": 2},
        )
    ]


def test_search_rejects_invalid_inputs_before_network() -> None:
    transport = Transport()
    resource = WebResource(transport)
    with pytest.raises(ValidationError):
        resource.search(" ", "q")
    with pytest.raises(ValidationError):
        resource.search("collection-1", " ")
    with pytest.raises(ValidationError):
        resource.search("collection-1", "q", max_results=21)
    assert transport.calls == []


@pytest.mark.asyncio
async def test_async_search_maps_real_web_search_contract() -> None:
    transport = AsyncTransport()
    assert (await AsyncWebResource(transport).search("collection-1", "q")).results[
        0
    ].title == "Result"
