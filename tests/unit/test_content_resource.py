from __future__ import annotations

import inspect
import os
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

import pytest
from pydantic import SecretStr
from pydantic import ValidationError as PydanticValidationError

from aegis_controltower._types import JsonValue
from aegis_controltower.exceptions import (
    ContentProcessingError,
    PollingTimeoutError,
    RequestError,
)
from aegis_controltower.models.content import (
    Content,
    ContentConnection,
    ContentSearchType,
    FileIngestRequest,
    FileUploadSession,
    IngestTextRequest,
    PipelineRunStatus,
)
from aegis_controltower.operations.content import (
    GET_CONTENT,
    GET_CONTENT_RESOURCE,
    GET_CONTENT_STATUS,
    INGEST_FILE_REFERENCE,
    INGEST_TEXT,
    INGEST_URI,
    IS_CONTENT_DONE,
    LIST_CONTENTS,
    REQUEST_FILE_UPLOAD,
    RETRY_FAILED_CONTENT,
    SEARCH_CONTENTS,
)
from aegis_controltower.resources.content import AsyncContentResource, ContentResource

CONTENT = {
    "id": "content-1",
    "collectionId": "collection-1",
    "title": "Architecture",
    "status": "QUEUED",
    "sourceType": "text",
    "sourceUri": "https://example.com/source",
    "resourceUri": "contents://content-1",
    "bestEvidenceUri": None,
    "snippet": "A reference",
    "score": 0.75,
    "fileType": "text/plain",
    "size": 42,
    "latestPipelineRunId": "run-1",
    "futureField": "ignored",
}

PAGE = {
    "items": [CONTENT],
    "pageInfo": {"endCursor": "opaque-content-cursor", "hasNextPage": True},
    "totalCount": 2,
}

STATUS_RUNNING = {
    "contentId": "content-1",
    "status": "RUNNING",
    "done": False,
    "pipelineRun": {
        "id": "run-1",
        "organizationId": "org-1",
        "collectionId": "collection-1",
        "contentId": "content-1",
        "attempt": 1,
        "status": "RUNNING",
        "currentStage": "extract",
        "traceId": "trace-1",
        "correlationId": "correlation-1",
        "stageStatuses": [{"stage": "extract", "status": "RUNNING", "message": "", "details": {}}],
    },
}

STATUS_DONE = {**STATUS_RUNNING, "status": "INDEXED", "done": True, "pipelineRun": None}

INGESTION_RESULT = {
    "accepted": True,
    "code": "INGESTION_ACCEPTED",
    "message": "Accepted",
    "contentId": "content-1",
    "pipelineRunId": "run-1",
    "tracking": {"requestId": "tracking-1"},
}


class FakeTransport:
    def __init__(
        self,
        responses: list[dict[str, Any]],
        *,
        upload_result: dict[str, Any] | None = None,
        upload_error: Exception | None = None,
        on_request_upload: Callable[[], None] | None = None,
    ) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []
        self.upload_result = upload_result
        self.upload_error = upload_error
        self.on_request_upload = on_request_upload
        self.upload_calls: list[dict[str, Any]] = []
        self.upload_stream: BinaryIO | None = None

    def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        self.calls.append((operation_name, query, variables))
        response = self.responses.pop(0)
        if operation_name == "RequestFileUpload" and self.on_request_upload is not None:
            self.on_request_upload()
        return response

    def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> dict[str, Any]:
        self.upload_stream = stream
        chunks: list[bytes] = []
        while chunk := stream.read(3):
            chunks.append(chunk)
        self.upload_calls.append(
            {
                "url": url,
                "token": token,
                "contentLength": content_length,
                "contentType": content_type,
                "body": b"".join(chunks),
            }
        )
        if self.upload_error is not None:
            raise self.upload_error
        assert self.upload_result is not None
        return self.upload_result


class FakeAsyncTransport:
    def __init__(
        self,
        responses: list[dict[str, Any]],
        *,
        upload_result: dict[str, Any] | None = None,
        upload_error: Exception | None = None,
        on_request_upload: Callable[[], None] | None = None,
    ) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Mapping[str, JsonValue]]] = []
        self.upload_result = upload_result
        self.upload_error = upload_error
        self.on_request_upload = on_request_upload
        self.upload_calls: list[dict[str, Any]] = []
        self.upload_stream: BinaryIO | None = None

    async def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        self.calls.append((operation_name, query, variables))
        response = self.responses.pop(0)
        if operation_name == "RequestFileUpload" and self.on_request_upload is not None:
            self.on_request_upload()
        return response

    async def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> dict[str, Any]:
        self.upload_stream = stream
        body = stream.read()
        self.upload_calls.append(
            {
                "url": url,
                "token": token,
                "contentLength": content_length,
                "contentType": content_type,
                "body": body,
            }
        )
        if self.upload_error is not None:
            raise self.upload_error
        assert self.upload_result is not None
        return self.upload_result


class MutableClock:
    def __init__(self) -> None:
        self.value = 0.0
        self.delays: list[float] = []

    def monotonic(self) -> float:
        return self.value

    def sleep(self, delay: float) -> None:
        self.delays.append(delay)
        self.value += delay

    async def async_sleep(self, delay: float) -> None:
        self.sleep(delay)


def upload_session(*, expires_at: str = "2099-08-13T01:15:00+00:00") -> dict[str, Any]:
    return {
        "accepted": True,
        "code": "UPLOAD_SESSION_CREATED",
        "message": "Upload session created",
        "uploadId": "upload-1",
        "uploadUrl": "https://uploads.example/session-1",
        "uploadToken": "delegated-upload-token-secret",
        "expiresAt": expires_at,
        "method": "PUT",
        "maxBytes": 1024,
    }


def upload_completion(file_name: str, mime_type: str, size: int) -> dict[str, Any]:
    return {
        "status": "uploaded",
        "code": "UPLOAD_COMPLETED",
        "message": "Upload completed",
        "fileRef": "aegis-object://bucket/upload-1",
        "sha256": "sha256:" + "a" * 64,
        "size": size,
        "fileName": file_name,
        "mimeType": mime_type,
    }


def test_content_response_models_are_immutable_additive_and_strict_for_enums() -> None:
    content = Content.model_validate(CONTENT)
    page = ContentConnection.model_validate(PAGE)

    assert page.items == [content]
    with pytest.raises(PydanticValidationError, match="frozen"):
        content.title = "Changed"  # type: ignore[misc]
    with pytest.raises(ValueError):
        ContentSearchType("UNKNOWN")
    with pytest.raises(ValueError):
        PipelineRunStatus("UNKNOWN")


def test_upload_session_requires_timezone_aware_expiry_and_redacts_token() -> None:
    session = FileUploadSession.model_validate(upload_session())

    assert session.expires_at.tzinfo is not None
    assert isinstance(session.upload_token, SecretStr)
    assert "delegated-upload-token-secret" not in repr(session)
    with pytest.raises(PydanticValidationError, match="timezone-aware"):
        FileUploadSession.model_validate(upload_session(expires_at="2099-08-13T01:15:00"))
    with pytest.raises(PydanticValidationError):
        FileUploadSession.model_validate({**upload_session(), "uploadToken": ""})


def test_request_models_restrict_uri_scheme_and_require_collection_id() -> None:
    request = IngestTextRequest(collectionId=" collection-1 ", text="body")

    assert request.collection_id == "collection-1"
    with pytest.raises(PydanticValidationError):
        IngestTextRequest(collectionId=" ", text="body")
    resource = ContentResource(FakeTransport([]))
    with pytest.raises(PydanticValidationError):
        resource.ingest_uri("collection-1", "file:///private/source")
    with pytest.raises(PydanticValidationError):
        resource.ingest_uri("collection-1", "ftp://example.com/source")


def test_file_request_requires_a_regular_readable_file(tmp_path: Path) -> None:
    regular = tmp_path / "source.txt"
    regular.write_bytes(b"body")
    request = FileIngestRequest(collectionId="collection-1", path=regular)

    assert request.path == regular
    with pytest.raises(PydanticValidationError):
        FileIngestRequest(collectionId="collection-1", path=tmp_path)

    unreadable = tmp_path / "unreadable.txt"
    unreadable.write_bytes(b"private")
    unreadable.chmod(0)
    try:
        if not os.access(unreadable, os.R_OK):
            with pytest.raises(PydanticValidationError):
                FileIngestRequest(collectionId="collection-1", path=unreadable)
    finally:
        unreadable.chmod(0o600)


def test_content_read_methods_use_exact_documents_variables_and_models() -> None:
    transport = FakeTransport(
        [
            {"contents": PAGE},
            {"searchContents": PAGE},
            {"content": CONTENT},
            {
                "contentResource": {
                    "contentId": "content-1",
                    "collectionId": "collection-1",
                    "title": "Architecture",
                    "resourceUri": "contents://content-1",
                    "sourceUri": None,
                    "mimeType": "text/markdown",
                    "text": "# Architecture",
                    "selectedChunkId": "chunk-1",
                }
            },
            {"contentStatus": STATUS_RUNNING},
            {"isContentDone": {"result": False}},
        ]
    )
    resource = ContentResource(transport)

    assert resource.list(["collection-1"], limit=2, after="opaque").total_count == 2
    assert (
        resource.search(
            " tenant isolation ",
            ["collection-1"],
            search_type=ContentSearchType.KEYWORD,
            limit=1,
        )
        .items[0]
        .id
        == "content-1"
    )
    assert resource.get("content-1").collection_id == "collection-1"
    assert resource.resource("content-1", chunk_id="chunk-1").selected_chunk_id == "chunk-1"
    assert resource.status("content-1").pipeline_run is not None
    assert resource.is_done("content-1") is False

    assert transport.calls == [
        (
            "ListContents",
            LIST_CONTENTS,
            {"collectionIds": ["collection-1"], "first": 2, "after": "opaque"},
        ),
        (
            "SearchContents",
            SEARCH_CONTENTS,
            {
                "query": "tenant isolation",
                "collectionIds": ["collection-1"],
                "searchType": "KEYWORD",
                "first": 1,
            },
        ),
        ("GetContent", GET_CONTENT, {"id": "content-1"}),
        (
            "GetContentResource",
            GET_CONTENT_RESOURCE,
            {"id": "content-1", "chunkId": "chunk-1"},
        ),
        ("GetContentStatus", GET_CONTENT_STATUS, {"id": "content-1"}),
        ("IsContentDone", IS_CONTENT_DONE, {"id": "content-1"}),
    ]


def test_content_list_and_resource_omit_empty_optional_variables() -> None:
    transport = FakeTransport(
        [
            {
                "contents": {
                    "items": [],
                    "pageInfo": {"endCursor": None, "hasNextPage": False},
                    "totalCount": 0,
                }
            },
            {
                "contentResource": {
                    "contentId": "content-1",
                    "collectionId": "collection-1",
                    "title": "Architecture",
                    "resourceUri": "contents://content-1",
                    "sourceUri": None,
                    "mimeType": "text/markdown",
                    "text": "body",
                    "selectedChunkId": None,
                }
            },
        ]
    )
    resource = ContentResource(transport)

    resource.list()
    resource.resource("content-1")

    assert transport.calls[0][2] == {"first": 100}
    assert transport.calls[1][2] == {"id": "content-1"}


def test_text_uri_and_retry_ingestion_forward_inputs_and_return_content_without_waiting() -> None:
    transport = FakeTransport(
        [
            {"ingestText": INGESTION_RESULT},
            {"content": CONTENT},
            {"ingestUri": INGESTION_RESULT},
            {"content": CONTENT},
            {"retryFailedContent": INGESTION_RESULT},
            {"content": CONTENT},
        ]
    )
    clock = MutableClock()
    resource = ContentResource(transport, sleep=clock.sleep, monotonic=clock.monotonic)

    assert (
        resource.ingest_text(
            "collection-1",
            "Architecture",
            title="Design",
            idempotency_key="idem-text",
            correlation_id="corr-text",
        ).id
        == "content-1"
    )
    assert (
        resource.ingest_uri(
            "collection-1",
            "https://example.com/design",
            name="Design URI",
            idempotency_key="idem-uri",
        ).id
        == "content-1"
    )
    assert resource.retry_failed("content-1").id == "content-1"

    assert transport.calls == [
        (
            "IngestText",
            INGEST_TEXT,
            {
                "input": {
                    "collectionId": "collection-1",
                    "text": "Architecture",
                    "title": "Design",
                    "idempotencyKey": "idem-text",
                    "correlationId": "corr-text",
                }
            },
        ),
        ("GetContent", GET_CONTENT, {"id": "content-1"}),
        (
            "IngestUri",
            INGEST_URI,
            {
                "input": {
                    "collectionId": "collection-1",
                    "url": "https://example.com/design",
                    "name": "Design URI",
                    "idempotencyKey": "idem-uri",
                }
            },
        ),
        ("GetContent", GET_CONTENT, {"id": "content-1"}),
        (
            "RetryFailedContent",
            RETRY_FAILED_CONTENT,
            {"input": {"contentId": "content-1"}},
        ),
        ("GetContent", GET_CONTENT, {"id": "content-1"}),
    ]
    assert clock.delays == []


def test_file_ingestion_performs_three_phase_upload_with_fallback_mime_and_exact_completion(
    tmp_path: Path,
) -> None:
    path = tmp_path / "architecture.unknown-extension"
    body = b"streamed architecture bytes"
    path.write_bytes(body)
    completion = upload_completion(path.name, "application/octet-stream", len(body))
    transport = FakeTransport(
        [
            {"requestFileUpload": upload_session()},
            {"ingestFileReference": INGESTION_RESULT},
            {"content": {**CONTENT, "sourceType": "file", "size": len(body)}},
        ],
        upload_result=completion,
    )

    content = ContentResource(transport).ingest_file(
        "collection-1", path, idempotency_key="idem-file"
    )

    assert content.id == "content-1"
    assert transport.upload_calls == [
        {
            "url": "https://uploads.example/session-1",
            "token": "delegated-upload-token-secret",
            "contentLength": len(body),
            "contentType": "application/octet-stream",
            "body": body,
        }
    ]
    request_call, reference_call, get_call = transport.calls
    assert request_call[0:2] == ("RequestFileUpload", REQUEST_FILE_UPLOAD)
    assert request_call[2]["input"] == {
        "collectionId": "collection-1",
        "fileName": path.name,
        "mimeType": "application/octet-stream",
        "size": len(body),
        "sha256": "fdc715174efeb7ae4e95ee723d6cad81c9d235fac77f062a04bc997280278b9e",
    }
    assert reference_call == (
        "IngestFileReference",
        INGEST_FILE_REFERENCE,
        {
            "input": {
                "collectionId": "collection-1",
                "fileName": completion["fileName"],
                "fileRef": completion["fileRef"],
                "mimeType": completion["mimeType"],
                "sha256": completion["sha256"],
                "size": completion["size"],
                "idempotencyKey": "idem-file",
            }
        },
    )
    assert get_call == ("GetContent", GET_CONTENT, {"id": "content-1"})
    assert transport.upload_stream is not None and transport.upload_stream.closed


def test_file_descriptor_closes_when_delegated_upload_fails(tmp_path: Path) -> None:
    path = tmp_path / "architecture.pdf"
    path.write_bytes(b"pdf bytes")
    transport = FakeTransport(
        [{"requestFileUpload": upload_session()}],
        upload_error=RequestError("upload failed"),
    )

    with pytest.raises(RequestError, match="upload failed"):
        ContentResource(transport).ingest_file("collection-1", path)

    assert transport.upload_stream is not None and transport.upload_stream.closed
    assert len(transport.calls) == 1


def test_file_ingestion_streams_the_validated_file_descriptor_when_path_is_replaced(
    tmp_path: Path,
) -> None:
    path = tmp_path / "architecture.pdf"
    original_body = b"validated architecture bytes"
    replacement_body = b"replacement file contents"
    path.write_bytes(original_body)
    replacement = tmp_path / "replacement.pdf"
    replacement.write_bytes(replacement_body)
    transport = FakeTransport(
        [
            {"requestFileUpload": upload_session()},
            {"ingestFileReference": INGESTION_RESULT},
            {"content": {**CONTENT, "sourceType": "file", "size": len(original_body)}},
        ],
        upload_result=upload_completion(path.name, "application/pdf", len(original_body)),
        on_request_upload=lambda: os.replace(replacement, path),
    )

    ContentResource(transport).ingest_file("collection-1", path)

    assert transport.upload_calls[0]["body"] == original_body
    assert transport.upload_calls[0]["contentLength"] == len(original_body)


def test_expired_upload_session_is_rejected_without_exposing_or_using_token(
    tmp_path: Path,
) -> None:
    path = tmp_path / "architecture.pdf"
    path.write_bytes(b"pdf bytes")
    secret = "delegated-upload-token-secret"
    transport = FakeTransport(
        [{"requestFileUpload": upload_session(expires_at="2020-01-01T00:00:00+00:00")}]
    )

    with pytest.raises(RequestError, match="expired") as raised:
        ContentResource(
            transport,
            now=lambda: datetime(2026, 8, 13, tzinfo=timezone.utc),
        ).ingest_file("collection-1", path)

    assert transport.upload_calls == []
    assert secret not in f"{raised.value!s} {raised.value!r}"


def test_wait_until_done_uses_monotonic_bounded_intervals_and_times_out() -> None:
    transport = FakeTransport([{"contentStatus": STATUS_RUNNING}] * 3)
    clock = MutableClock()
    resource = ContentResource(transport, sleep=clock.sleep, monotonic=clock.monotonic)

    with pytest.raises(PollingTimeoutError) as raised:
        resource.wait_until_done("content-1", timeout=5.0, poll_interval=2.0)

    assert clock.delays == [2.0, 2.0, 1.0]
    assert len(transport.calls) == 3
    assert raised.value.details == {"contentId": "content-1", "timeout": 5.0}


def test_wait_until_done_returns_success_and_raises_terminal_processing_failure() -> None:
    clock = MutableClock()
    successful = FakeTransport([{"contentStatus": STATUS_RUNNING}, {"contentStatus": STATUS_DONE}])
    success = ContentResource(
        successful, sleep=clock.sleep, monotonic=clock.monotonic
    ).wait_until_done("content-1")

    assert success.done is True
    assert clock.delays == [2.0]

    failed_status = {
        **STATUS_RUNNING,
        "status": "FAILED",
        "pipelineRun": {**STATUS_RUNNING["pipelineRun"], "status": "FAILED"},
    }
    with pytest.raises(ContentProcessingError) as raised:
        ContentResource(FakeTransport([{"contentStatus": failed_status}])).wait_until_done(
            "content-1"
        )

    assert raised.value.details == {"contentId": "content-1", "status": "FAILED"}


@pytest.mark.asyncio
async def test_async_file_ingestion_streams_the_validated_file_descriptor_when_path_is_replaced(
    tmp_path: Path,
) -> None:
    path = tmp_path / "async.pdf"
    original_body = b"validated asynchronous bytes"
    replacement_body = b"replacement asynchronous bytes"
    path.write_bytes(original_body)
    replacement = tmp_path / "replacement-async.pdf"
    replacement.write_bytes(replacement_body)
    transport = FakeAsyncTransport(
        [
            {"requestFileUpload": upload_session()},
            {"ingestFileReference": INGESTION_RESULT},
            {"content": {**CONTENT, "sourceType": "file", "size": len(original_body)}},
        ],
        upload_result=upload_completion(path.name, "application/pdf", len(original_body)),
        on_request_upload=lambda: os.replace(replacement, path),
    )

    await AsyncContentResource(transport).ingest_file("collection-1", path)

    assert transport.upload_calls[0]["body"] == original_body
    assert transport.upload_calls[0]["contentLength"] == len(original_body)


@pytest.mark.asyncio
async def test_async_file_descriptor_closes_when_delegated_upload_fails(tmp_path: Path) -> None:
    path = tmp_path / "async.pdf"
    path.write_bytes(b"pdf bytes")
    transport = FakeAsyncTransport(
        [{"requestFileUpload": upload_session()}],
        upload_error=RequestError("upload failed"),
    )

    with pytest.raises(RequestError, match="upload failed"):
        await AsyncContentResource(transport).ingest_file("collection-1", path)

    assert transport.upload_stream is not None and transport.upload_stream.closed


@pytest.mark.asyncio
async def test_async_content_resource_has_real_upload_polling_and_signature_parity(
    tmp_path: Path,
) -> None:
    path = tmp_path / "async.txt"
    body = b"async bytes"
    path.write_bytes(body)
    transport = FakeAsyncTransport(
        [
            {"requestFileUpload": upload_session()},
            {"ingestFileReference": INGESTION_RESULT},
            {"contentStatus": STATUS_RUNNING},
            {"contentStatus": STATUS_DONE},
            {"content": CONTENT},
        ],
        upload_result=upload_completion(path.name, "text/plain", len(body)),
    )
    clock = MutableClock()
    resource = AsyncContentResource(
        transport,
        sleep=clock.async_sleep,
        monotonic=clock.monotonic,
    )

    content = await resource.ingest_file("collection-1", path, wait=True)

    assert content.id == "content-1"
    assert transport.upload_calls[0]["body"] == body
    assert clock.delays == [2.0]

    methods = {
        "list",
        "search",
        "get",
        "resource",
        "status",
        "is_done",
        "ingest_text",
        "ingest_uri",
        "ingest_file",
        "retry_failed",
        "wait_until_done",
    }
    for name in methods:
        sync = inspect.signature(getattr(ContentResource, name))
        asynchronous = inspect.signature(getattr(AsyncContentResource, name))
        assert list(sync.parameters.values())[1:] == list(asynchronous.parameters.values())[1:]
