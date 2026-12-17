"""Synchronous and asynchronous content resources."""

from __future__ import annotations

import asyncio
import hashlib
import mimetypes
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Protocol, cast

from pydantic import BaseModel

from .._connector_transport import AsyncConnectorDispatcher, ConnectorDispatcher
from .._types import JsonValue
from ..exceptions import (
    AuthenticationError,
    ConfigurationError,
    ContentProcessingError,
    PollingTimeoutError,
    RequestError,
)
from ..models.content import (
    Content,
    ContentConnection,
    ContentIdRequest,
    ContentOriginal,
    ContentOriginalRange,
    ContentResourceRequest,
    ContentSearchType,
    ContentStatus,
    FileIngestRequest,
    FileUploadSession,
    IngestFileReferenceRequest,
    IngestionResult,
    IngestTextRequest,
    IngestUriRequest,
    IsContentDone,
    ListContentsRequest,
    PollOptions,
    RequestFileUploadRequest,
    RetryFailedContentRequest,
    SearchContentsRequest,
    UploadCompletion,
    WaitOptions,
)
from ..models.content import (
    ContentResource as ContentResourceModel,
)
from ..operations.content import (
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
from ._content_original import (
    CAPABILITY,
    MAX_CHUNK_BYTES,
    MAX_RESPONSE_BYTES,
    OriginalDownload,
    check_chunk_size,
    original_arguments,
    original_descriptor,
    original_range,
    original_transport_error,
    range_arguments,
)

_CHUNK_SIZE = 64 * 1024
_FAILED_CONTENT_STATUSES = frozenset({"FAILED", "ERROR", "CANCELLED", "DELETED"})
_FAILED_PIPELINE_STATUSES = frozenset({"FAILED", "CANCELLED"})


class _SyncContentTransport(Protocol):
    """Internal structural type for sync content HTTP operations."""

    def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        """Execute a GraphQL document."""

    def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> dict[str, Any]:
        """Stream bytes to a delegated upload URL."""


class _AsyncContentTransport(Protocol):
    """Internal structural type for async content HTTP operations."""

    async def execute(
        self,
        operation_name: str,
        query: str,
        variables: Mapping[str, JsonValue],
    ) -> dict[str, Any]:
        """Execute a GraphQL document."""

    async def upload(
        self,
        url: str,
        token: str,
        stream: BinaryIO,
        content_length: int,
        content_type: str,
    ) -> dict[str, Any]:
        """Stream bytes to a delegated upload URL."""


def _always_open() -> None:
    return None


def _root(data: Mapping[str, Any], name: str) -> Any:
    if name not in data:
        raise RequestError("ControlTower returned an incomplete GraphQL response")
    return data[name]


def _variables(model: BaseModel) -> dict[str, JsonValue]:
    return cast(
        dict[str, JsonValue], model.model_dump(by_alias=True, exclude_none=True, mode="json")
    )


def _content_id(result: IngestionResult) -> str:
    if result.content_id is None:
        raise RequestError("ControlTower accepted ingestion without a content identifier")
    return result.content_id


def _sha256_stream(stream: BinaryIO) -> str:
    """Hash an open upload descriptor and rewind it for streaming."""
    digest = hashlib.sha256()
    while chunk := stream.read(_CHUNK_SIZE):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def _mime_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def _is_failed(status: ContentStatus) -> bool:
    if status.status.upper() in _FAILED_CONTENT_STATUSES:
        return True
    pipeline_run = status.pipeline_run
    return pipeline_run is not None and pipeline_run.status.value in _FAILED_PIPELINE_STATUSES


def _processing_error(status: ContentStatus) -> ContentProcessingError:
    return ContentProcessingError(
        "ControlTower content processing ended in failure",
        details={"contentId": status.content_id, "status": status.status},
    )


class ContentResource:
    """Synchronous content reads, ingestion, upload, and polling operations."""

    def __init__(
        self,
        transport: _SyncContentTransport,
        *,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        _original_dispatcher: ConnectorDispatcher | None = None,
        _ensure_open: Callable[[], None] = _always_open,
    ) -> None:
        """Initialize a synchronous content resource.

        Args:
            transport: Internal authenticated HTTP transport.
            sleep: Blocking polling delay function.
            monotonic: Monotonic clock used for polling deadlines.
            now: Timezone-aware wall clock used for upload expiry.
            _ensure_open: Internal client lifecycle guard.
        """
        self._transport = transport
        self._original_dispatcher = _original_dispatcher
        self._sleep = sleep
        self._monotonic = monotonic
        self._now = now
        self._ensure_open = _ensure_open

    def list(
        self,
        collection_ids: Sequence[str] = (),
        limit: int = 100,
        after: str | None = None,
    ) -> ContentConnection:
        """List a cursor page of visible content.

        Args:
            collection_ids: Optional authorized collection scope.
            limit: Maximum results from 1 through 100.
            after: Opaque cursor returned by an earlier page.

        Returns:
            A typed content connection.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ListContentsRequest(
            collectionIds=list(collection_ids) or None,
            first=limit,
            after=after,
        )
        data = self._transport.execute("ListContents", LIST_CONTENTS, _variables(request))
        return ContentConnection.model_validate(_root(data, "contents"))

    def search(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        search_type: ContentSearchType = ContentSearchType.HYBRID,
        limit: int = 100,
    ) -> ContentConnection:
        """Search visible content.

        Args:
            query: Non-empty search query of at most 4,096 characters.
            collection_ids: Optional authorized collection scope.
            search_type: Search strategy.
            limit: Maximum results from 1 through 100.

        Returns:
            A typed, non-cursor search result connection.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = SearchContentsRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            searchType=search_type,
            first=limit,
        )
        data = self._transport.execute("SearchContents", SEARCH_CONTENTS, _variables(request))
        return ContentConnection.model_validate(_root(data, "searchContents"))

    def get(self, content_id: str) -> Content:
        """Get metadata for one visible content item.

        Args:
            content_id: Content identifier.

        Returns:
            The requested content metadata.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentIdRequest(id=content_id)
        data = self._transport.execute("GetContent", GET_CONTENT, {"id": request.id})
        return Content.model_validate(_root(data, "content"))

    def resource(self, content_id: str, chunk_id: str | None = None) -> ContentResourceModel:
        """Resolve content text and resource metadata.

        Args:
            content_id: Content identifier.
            chunk_id: Optional selected chunk identifier.

        Returns:
            Resolved content resource data.

        Raises:
            pydantic.ValidationError: If an identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentResourceRequest(id=content_id, chunkId=chunk_id)
        data = self._transport.execute(
            "GetContentResource", GET_CONTENT_RESOURCE, _variables(request)
        )
        return ContentResourceModel.model_validate(_root(data, "contentResource"))

    def original(
        self, organization_id: str, collection_id: str, content_id: str, source_revision: str
    ) -> ContentOriginal:
        """Read metadata for the exact retained revision through the agent gateway.

        Args:
            organization_id: Organization that must match the configured agent key.
            collection_id: Collection that owns the retained content.
            content_id: Content identifier.
            source_revision: Exact opaque revision of the admitted original.

        Returns:
            The original descriptor, including admitted MIME type, byte size, and SHA-256.

        Raises:
            ControlTowerError: If the input is invalid or original access fails.
        """
        arguments = original_arguments(organization_id, collection_id, content_id, source_revision)
        return original_descriptor(self._execute_original(arguments), arguments)

    def original_range(
        self,
        organization_id: str,
        collection_id: str,
        content_id: str,
        source_revision: str,
        *,
        offset: int,
        length: int,
    ) -> ContentOriginalRange:
        """Read one bounded range from the exact retained revision.

        Offset is inclusive; length is 1..262144 bytes. Each call reauthorizes
        through the agent gateway. The descriptor and range framing are verified;
        callers assembling partial ranges must verify the complete size and SHA-256.
        A range containing the entire file also verifies its SHA-256 here.

        Args:
            organization_id: Organization matching the configured agent key.
            collection_id: Collection owning the retained content.
            content_id: Content identifier.
            source_revision: Exact opaque admitted revision.
            offset: Inclusive byte offset, from 0 through 2147483647.
            length: Requested byte count, from 1 through 262144.

        Returns:
            Verified descriptor, actual offset, decoded bytes, and EOF indicator.

        Raises:
            ControlTowerError: If input, authorization, transport, or range validation fails.
        """
        arguments = range_arguments(
            organization_id,
            collection_id,
            content_id,
            source_revision,
            offset=offset,
            length=length,
        )
        return original_range(self._execute_original(arguments), arguments)

    def iter_original(
        self,
        organization_id: str,
        collection_id: str,
        content_id: str,
        source_revision: str,
        *,
        chunk_size: int = MAX_CHUNK_BYTES,
    ) -> Iterator[bytes]:
        """Yield authorized original byte ranges and verify size and SHA-256 at EOF.

        Consume the iterator to completion before accepting the complete file.

        Args:
            organization_id: Organization that must match the configured agent key.
            collection_id: Collection that owns the retained content.
            content_id: Content identifier.
            source_revision: Exact opaque revision of the admitted original.
            chunk_size: Maximum bytes to request per range, from 1 through 262144.

        Returns:
            An iterator of contiguous byte chunks from the retained original.

        Raises:
            ControlTowerError: If the input is invalid, access fails, or verification fails.
        """
        check_chunk_size(chunk_size)
        arguments = original_arguments(organization_id, collection_id, content_id, source_revision)
        result = self._execute_original(arguments)
        download = OriginalDownload(original_descriptor(result, arguments), arguments, chunk_size)
        while not download.done:
            chunk = download.accept(self._execute_original(download.range_arguments()))
            if chunk:
                yield chunk

    def _execute_original(self, arguments: dict[str, JsonValue]) -> dict[str, Any]:
        self._ensure_open()
        if self._original_dispatcher is None:
            raise ConfigurationError("ControlTower agent gateway is required for original reads")
        try:
            return self._original_dispatcher.execute_proxy(
                CAPABILITY, {"arguments": arguments}, max_response_bytes=MAX_RESPONSE_BYTES
            )
        except (RequestError, AuthenticationError) as error:
            original_transport_error(error)

    def status(self, content_id: str) -> ContentStatus:
        """Get the latest processing status for content.

        Args:
            content_id: Content identifier.

        Returns:
            Current content and pipeline status.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentIdRequest(id=content_id)
        data = self._transport.execute("GetContentStatus", GET_CONTENT_STATUS, {"id": request.id})
        return ContentStatus.model_validate(_root(data, "contentStatus"))

    def is_done(self, content_id: str) -> bool:
        """Check whether content completed successfully.

        Args:
            content_id: Content identifier.

        Returns:
            True only for successful server-defined completion.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentIdRequest(id=content_id)
        data = self._transport.execute("IsContentDone", IS_CONTENT_DONE, {"id": request.id})
        return IsContentDone.model_validate(_root(data, "isContentDone")).result

    def ingest_text(
        self,
        collection_id: str,
        text: str,
        title: str = "",
        wait: bool = False,
        timeout: float = 300.0,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> Content:
        """Ingest text and return its content metadata.

        Args:
            collection_id: Destination collection identifier.
            text: Non-empty source text.
            title: Optional content title.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.
            idempotency_key: Optional caller-stable replay key.
            correlation_id: Optional workflow correlation identifier.

        Returns:
            Initial or successfully processed content metadata.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If an API request fails.

        Examples:
            ```python
            from aegis_controltower import ControlTower

            with ControlTower() as client:
                content = client.content.ingest_text("collection-id", "Architecture notes")
            ```
        """
        self._ensure_open()
        options = WaitOptions(wait=wait, timeout=timeout)
        request = IngestTextRequest(
            collectionId=collection_id,
            text=text,
            title=title,
            idempotencyKey=idempotency_key,
            correlationId=correlation_id,
        )
        data = self._transport.execute("IngestText", INGEST_TEXT, {"input": _variables(request)})
        result = IngestionResult.model_validate(_root(data, "ingestText"))
        return self._finish_ingestion(result, options)

    def ingest_uri(
        self,
        collection_id: str,
        url: str,
        name: str = "",
        wait: bool = False,
        timeout: float = 300.0,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> Content:
        """Ingest an HTTP(S) URI and return its content metadata.

        Args:
            collection_id: Destination collection identifier.
            url: Absolute HTTP or HTTPS source URL.
            name: Optional content name.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.
            idempotency_key: Optional caller-stable replay key.
            correlation_id: Optional workflow correlation identifier.

        Returns:
            Initial or successfully processed content metadata.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If an API request fails.

        Examples:
            ```python
            from aegis_controltower import ControlTower

            with ControlTower() as client:
                content = client.content.ingest_uri(
                    "collection-id", "https://example.com/architecture"
                )
            ```
        """
        self._ensure_open()
        options = WaitOptions(wait=wait, timeout=timeout)
        request = IngestUriRequest(
            collectionId=collection_id,
            url=url,
            name=name,
            idempotencyKey=idempotency_key,
            correlationId=correlation_id,
        )
        data = self._transport.execute("IngestUri", INGEST_URI, {"input": _variables(request)})
        result = IngestionResult.model_validate(_root(data, "ingestUri"))
        return self._finish_ingestion(result, options)

    def ingest_file(
        self,
        collection_id: str,
        path: str | Path,
        wait: bool = False,
        timeout: float = 300.0,
        idempotency_key: str | None = None,
    ) -> Content:
        """Stream a local file through a delegated three-phase upload.

        Args:
            collection_id: Destination collection identifier.
            path: Path to a readable regular file.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.
            idempotency_key: Optional caller-stable replay key.

        Returns:
            Initial or successfully processed content metadata.

        Raises:
            pydantic.ValidationError: If an argument or path is invalid.
            RequestError: If the delegated upload expires or is malformed.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If an API request fails.

        Examples:
            ```python
            from aegis_controltower import ControlTower

            with ControlTower() as client:
                content = client.content.ingest_file("collection-id", "architecture.pdf")
            ```
        """
        self._ensure_open()
        request = FileIngestRequest(
            collectionId=collection_id,
            path=Path(path),
            wait=wait,
            timeout=timeout,
            idempotencyKey=idempotency_key,
        )
        mime_type = _mime_type(request.path)
        with request.path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            allocation = RequestFileUploadRequest(
                collectionId=request.collection_id,
                fileName=request.path.name,
                mimeType=mime_type,
                size=size,
                sha256=_sha256_stream(stream),
            )
            data = self._transport.execute(
                "RequestFileUpload", REQUEST_FILE_UPLOAD, {"input": _variables(allocation)}
            )
            session = FileUploadSession.model_validate(_root(data, "requestFileUpload"))
            if size > session.max_bytes:
                raise RequestError("Local file exceeds the delegated upload size limit")
            if self._now() >= session.expires_at:
                raise RequestError("Delegated upload session expired before transfer")
            uploaded_data = self._transport.upload(
                session.upload_url,
                session.upload_token.get_secret_value(),
                stream,
                size,
                mime_type,
            )
        uploaded = UploadCompletion.model_validate(uploaded_data)
        reference = IngestFileReferenceRequest(
            collectionId=request.collection_id,
            fileName=uploaded.file_name,
            fileRef=uploaded.file_ref,
            mimeType=uploaded.mime_type,
            sha256=uploaded.sha256,
            size=uploaded.size,
            idempotencyKey=request.idempotency_key,
        )
        result_data = self._transport.execute(
            "IngestFileReference",
            INGEST_FILE_REFERENCE,
            {"input": _variables(reference)},
        )
        result = IngestionResult.model_validate(_root(result_data, "ingestFileReference"))
        return self._finish_ingestion(
            result,
            WaitOptions(wait=request.wait, timeout=request.timeout),
        )

    def retry_failed(
        self,
        content_id: str,
        wait: bool = False,
        timeout: float = 300.0,
    ) -> Content:
        """Retry one failed content item.

        Args:
            content_id: Failed content identifier.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.

        Returns:
            Initial or successfully reprocessed content metadata.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ContentProcessingError: If retry processing fails terminally.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If the retry request fails.
        """
        self._ensure_open()
        options = WaitOptions(wait=wait, timeout=timeout)
        request = RetryFailedContentRequest(contentId=content_id)
        data = self._transport.execute(
            "RetryFailedContent",
            RETRY_FAILED_CONTENT,
            {"input": _variables(request)},
        )
        result = IngestionResult.model_validate(_root(data, "retryFailedContent"))
        return self._finish_ingestion(result, options)

    def wait_until_done(
        self,
        content_id: str,
        timeout: float = 300.0,
        poll_interval: float = 2.0,
    ) -> ContentStatus:
        """Poll until content succeeds, fails, or reaches the client deadline.

        Args:
            content_id: Content identifier.
            timeout: Maximum client-side wait in seconds.
            poll_interval: Delay between status requests in seconds.

        Returns:
            Successful terminal content status.

        Raises:
            pydantic.ValidationError: If polling controls are invalid.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the monotonic deadline expires.
            ControlTowerError: If a status request fails.

        Examples:
            ```python
            from aegis_controltower import ControlTower

            with ControlTower() as client:
                status = client.content.wait_until_done("content-id")
            ```
        """
        self._ensure_open()
        options = PollOptions(
            contentId=content_id,
            timeout=timeout,
            pollInterval=poll_interval,
        )
        deadline = self._monotonic() + options.timeout
        first_request = True
        while first_request or self._monotonic() < deadline:
            first_request = False
            status = self.status(options.content_id)
            if _is_failed(status):
                raise _processing_error(status)
            if status.done:
                return status
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                break
            self._sleep(min(options.poll_interval, remaining))
        raise PollingTimeoutError(
            "Content processing did not finish before the polling deadline",
            details={"contentId": options.content_id, "timeout": options.timeout},
        )

    def _finish_ingestion(self, result: IngestionResult, options: WaitOptions) -> Content:
        content_id = _content_id(result)
        if options.wait:
            self.wait_until_done(content_id, timeout=options.timeout)
        return self.get(content_id)


class AsyncContentResource:
    """Asynchronous content reads, ingestion, upload, and polling operations."""

    def __init__(
        self,
        transport: _AsyncContentTransport,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        _original_dispatcher: AsyncConnectorDispatcher | None = None,
        _ensure_open: Callable[[], None] = _always_open,
    ) -> None:
        """Initialize an asynchronous content resource.

        Args:
            transport: Internal authenticated asynchronous HTTP transport.
            sleep: Awaitable polling delay function.
            monotonic: Monotonic clock used for polling deadlines.
            now: Timezone-aware wall clock used for upload expiry.
            _ensure_open: Internal client lifecycle guard.
        """
        self._transport = transport
        self._original_dispatcher = _original_dispatcher
        self._sleep = sleep
        self._monotonic = monotonic
        self._now = now
        self._ensure_open = _ensure_open

    async def list(
        self,
        collection_ids: Sequence[str] = (),
        limit: int = 100,
        after: str | None = None,
    ) -> ContentConnection:
        """List a cursor page of visible content asynchronously.

        Args:
            collection_ids: Optional authorized collection scope.
            limit: Maximum results from 1 through 100.
            after: Opaque cursor returned by an earlier page.

        Returns:
            A typed content connection.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ListContentsRequest(
            collectionIds=list(collection_ids) or None,
            first=limit,
            after=after,
        )
        data = await self._transport.execute("ListContents", LIST_CONTENTS, _variables(request))
        return ContentConnection.model_validate(_root(data, "contents"))

    async def search(
        self,
        query: str,
        collection_ids: Sequence[str] = (),
        search_type: ContentSearchType = ContentSearchType.HYBRID,
        limit: int = 100,
    ) -> ContentConnection:
        """Search visible content asynchronously.

        Args:
            query: Non-empty search query of at most 4,096 characters.
            collection_ids: Optional authorized collection scope.
            search_type: Search strategy.
            limit: Maximum results from 1 through 100.

        Returns:
            A typed, non-cursor search result connection.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = SearchContentsRequest(
            query=query,
            collectionIds=list(collection_ids) or None,
            searchType=search_type,
            first=limit,
        )
        data = await self._transport.execute("SearchContents", SEARCH_CONTENTS, _variables(request))
        return ContentConnection.model_validate(_root(data, "searchContents"))

    async def get(self, content_id: str) -> Content:
        """Get metadata for one visible content item asynchronously.

        Args:
            content_id: Content identifier.

        Returns:
            The requested content metadata.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentIdRequest(id=content_id)
        data = await self._transport.execute("GetContent", GET_CONTENT, {"id": request.id})
        return Content.model_validate(_root(data, "content"))

    async def resource(self, content_id: str, chunk_id: str | None = None) -> ContentResourceModel:
        """Resolve content text and resource metadata asynchronously.

        Args:
            content_id: Content identifier.
            chunk_id: Optional selected chunk identifier.

        Returns:
            Resolved content resource data.

        Raises:
            pydantic.ValidationError: If an identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentResourceRequest(id=content_id, chunkId=chunk_id)
        data = await self._transport.execute(
            "GetContentResource", GET_CONTENT_RESOURCE, _variables(request)
        )
        return ContentResourceModel.model_validate(_root(data, "contentResource"))

    async def original(
        self, organization_id: str, collection_id: str, content_id: str, source_revision: str
    ) -> ContentOriginal:
        """Read metadata for the exact retained revision through the agent gateway.

        Args:
            organization_id: Organization that must match the configured agent key.
            collection_id: Collection that owns the retained content.
            content_id: Content identifier.
            source_revision: Exact opaque revision of the admitted original.

        Returns:
            The original descriptor, including admitted MIME type, byte size, and SHA-256.

        Raises:
            ControlTowerError: If the input is invalid or original access fails.
        """
        arguments = original_arguments(organization_id, collection_id, content_id, source_revision)
        return original_descriptor(await self._execute_original(arguments), arguments)

    async def original_range(
        self,
        organization_id: str,
        collection_id: str,
        content_id: str,
        source_revision: str,
        *,
        offset: int,
        length: int,
    ) -> ContentOriginalRange:
        """Read one bounded range from the exact retained revision.

        Offset is inclusive; length is 1..262144 bytes. Each call reauthorizes
        through the agent gateway. The descriptor and range framing are verified;
        callers assembling partial ranges must verify the complete size and SHA-256.
        A range containing the entire file also verifies its SHA-256 here.

        Args:
            organization_id: Organization matching the configured agent key.
            collection_id: Collection owning the retained content.
            content_id: Content identifier.
            source_revision: Exact opaque admitted revision.
            offset: Inclusive byte offset, from 0 through 2147483647.
            length: Requested byte count, from 1 through 262144.

        Returns:
            Verified descriptor, actual offset, decoded bytes, and EOF indicator.

        Raises:
            ControlTowerError: If input, authorization, transport, or range validation fails.
        """
        arguments = range_arguments(
            organization_id,
            collection_id,
            content_id,
            source_revision,
            offset=offset,
            length=length,
        )
        return original_range(await self._execute_original(arguments), arguments)

    async def iter_original(
        self,
        organization_id: str,
        collection_id: str,
        content_id: str,
        source_revision: str,
        *,
        chunk_size: int = MAX_CHUNK_BYTES,
    ) -> AsyncIterator[bytes]:
        """Yield authorized original byte ranges and verify size and SHA-256 at EOF.

        Consume the iterator to completion before accepting the complete file.

        Args:
            organization_id: Organization that must match the configured agent key.
            collection_id: Collection that owns the retained content.
            content_id: Content identifier.
            source_revision: Exact opaque revision of the admitted original.
            chunk_size: Maximum bytes to request per range, from 1 through 262144.

        Returns:
            An iterator of contiguous byte chunks from the retained original.

        Raises:
            ControlTowerError: If the input is invalid, access fails, or verification fails.
        """
        check_chunk_size(chunk_size)
        arguments = original_arguments(organization_id, collection_id, content_id, source_revision)
        result = await self._execute_original(arguments)
        download = OriginalDownload(original_descriptor(result, arguments), arguments, chunk_size)
        while not download.done:
            chunk = download.accept(await self._execute_original(download.range_arguments()))
            if chunk:
                yield chunk

    async def _execute_original(self, arguments: dict[str, JsonValue]) -> dict[str, Any]:
        self._ensure_open()
        if self._original_dispatcher is None:
            raise ConfigurationError("ControlTower agent gateway is required for original reads")
        try:
            return await self._original_dispatcher.execute_proxy(
                CAPABILITY, {"arguments": arguments}, max_response_bytes=MAX_RESPONSE_BYTES
            )
        except (RequestError, AuthenticationError) as error:
            original_transport_error(error)

    async def status(self, content_id: str) -> ContentStatus:
        """Get the latest processing status for content asynchronously.

        Args:
            content_id: Content identifier.

        Returns:
            Current content and pipeline status.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentIdRequest(id=content_id)
        data = await self._transport.execute(
            "GetContentStatus", GET_CONTENT_STATUS, {"id": request.id}
        )
        return ContentStatus.model_validate(_root(data, "contentStatus"))

    async def is_done(self, content_id: str) -> bool:
        """Check whether content completed successfully asynchronously.

        Args:
            content_id: Content identifier.

        Returns:
            True only for successful server-defined completion.

        Raises:
            pydantic.ValidationError: If the identifier is empty.
            ControlTowerError: If the API request fails.
        """
        self._ensure_open()
        request = ContentIdRequest(id=content_id)
        data = await self._transport.execute("IsContentDone", IS_CONTENT_DONE, {"id": request.id})
        return IsContentDone.model_validate(_root(data, "isContentDone")).result

    async def ingest_text(
        self,
        collection_id: str,
        text: str,
        title: str = "",
        wait: bool = False,
        timeout: float = 300.0,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> Content:
        """Ingest text and return its content metadata asynchronously.

        Args:
            collection_id: Destination collection identifier.
            text: Non-empty source text.
            title: Optional content title.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.
            idempotency_key: Optional caller-stable replay key.
            correlation_id: Optional workflow correlation identifier.

        Returns:
            Initial or successfully processed content metadata.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If an API request fails.

        Examples:
            ```python
            from aegis_controltower import AsyncControlTower

            async with AsyncControlTower() as client:
                content = await client.content.ingest_text(
                    "collection-id", "Architecture notes"
                )
            ```
        """
        self._ensure_open()
        options = WaitOptions(wait=wait, timeout=timeout)
        request = IngestTextRequest(
            collectionId=collection_id,
            text=text,
            title=title,
            idempotencyKey=idempotency_key,
            correlationId=correlation_id,
        )
        data = await self._transport.execute(
            "IngestText", INGEST_TEXT, {"input": _variables(request)}
        )
        result = IngestionResult.model_validate(_root(data, "ingestText"))
        return await self._finish_ingestion(result, options)

    async def ingest_uri(
        self,
        collection_id: str,
        url: str,
        name: str = "",
        wait: bool = False,
        timeout: float = 300.0,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> Content:
        """Ingest an HTTP(S) URI and return its content metadata asynchronously.

        Args:
            collection_id: Destination collection identifier.
            url: Absolute HTTP or HTTPS source URL.
            name: Optional content name.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.
            idempotency_key: Optional caller-stable replay key.
            correlation_id: Optional workflow correlation identifier.

        Returns:
            Initial or successfully processed content metadata.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If an API request fails.

        Examples:
            ```python
            from aegis_controltower import AsyncControlTower

            async with AsyncControlTower() as client:
                content = await client.content.ingest_uri(
                    "collection-id", "https://example.com/architecture"
                )
            ```
        """
        self._ensure_open()
        options = WaitOptions(wait=wait, timeout=timeout)
        request = IngestUriRequest(
            collectionId=collection_id,
            url=url,
            name=name,
            idempotencyKey=idempotency_key,
            correlationId=correlation_id,
        )
        data = await self._transport.execute(
            "IngestUri", INGEST_URI, {"input": _variables(request)}
        )
        result = IngestionResult.model_validate(_root(data, "ingestUri"))
        return await self._finish_ingestion(result, options)

    async def ingest_file(
        self,
        collection_id: str,
        path: str | Path,
        wait: bool = False,
        timeout: float = 300.0,
        idempotency_key: str | None = None,
    ) -> Content:
        """Stream a local file through a delegated three-phase upload asynchronously.

        Args:
            collection_id: Destination collection identifier.
            path: Path to a readable regular file.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.
            idempotency_key: Optional caller-stable replay key.

        Returns:
            Initial or successfully processed content metadata.

        Raises:
            pydantic.ValidationError: If an argument or path is invalid.
            RequestError: If the delegated upload expires or is malformed.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If an API request fails.

        Examples:
            ```python
            from aegis_controltower import AsyncControlTower

            async with AsyncControlTower() as client:
                content = await client.content.ingest_file(
                    "collection-id", "architecture.pdf"
                )
            ```
        """
        self._ensure_open()
        request = FileIngestRequest(
            collectionId=collection_id,
            path=Path(path),
            wait=wait,
            timeout=timeout,
            idempotencyKey=idempotency_key,
        )
        mime_type = _mime_type(request.path)
        with request.path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            digest = await asyncio.to_thread(_sha256_stream, stream)
            allocation = RequestFileUploadRequest(
                collectionId=request.collection_id,
                fileName=request.path.name,
                mimeType=mime_type,
                size=size,
                sha256=digest,
            )
            data = await self._transport.execute(
                "RequestFileUpload", REQUEST_FILE_UPLOAD, {"input": _variables(allocation)}
            )
            session = FileUploadSession.model_validate(_root(data, "requestFileUpload"))
            if size > session.max_bytes:
                raise RequestError("Local file exceeds the delegated upload size limit")
            if self._now() >= session.expires_at:
                raise RequestError("Delegated upload session expired before transfer")
            uploaded_data = await self._transport.upload(
                session.upload_url,
                session.upload_token.get_secret_value(),
                stream,
                size,
                mime_type,
            )
        uploaded = UploadCompletion.model_validate(uploaded_data)
        reference = IngestFileReferenceRequest(
            collectionId=request.collection_id,
            fileName=uploaded.file_name,
            fileRef=uploaded.file_ref,
            mimeType=uploaded.mime_type,
            sha256=uploaded.sha256,
            size=uploaded.size,
            idempotencyKey=request.idempotency_key,
        )
        result_data = await self._transport.execute(
            "IngestFileReference",
            INGEST_FILE_REFERENCE,
            {"input": _variables(reference)},
        )
        result = IngestionResult.model_validate(_root(result_data, "ingestFileReference"))
        return await self._finish_ingestion(
            result,
            WaitOptions(wait=request.wait, timeout=request.timeout),
        )

    async def retry_failed(
        self,
        content_id: str,
        wait: bool = False,
        timeout: float = 300.0,
    ) -> Content:
        """Retry one failed content item asynchronously.

        Args:
            content_id: Failed content identifier.
            wait: Wait for successful terminal processing when true.
            timeout: Maximum client-side wait in seconds.

        Returns:
            Initial or successfully reprocessed content metadata.

        Raises:
            pydantic.ValidationError: If an argument is invalid.
            ContentProcessingError: If retry processing fails terminally.
            PollingTimeoutError: If the client-side polling deadline expires.
            ControlTowerError: If the retry request fails.
        """
        self._ensure_open()
        options = WaitOptions(wait=wait, timeout=timeout)
        request = RetryFailedContentRequest(contentId=content_id)
        data = await self._transport.execute(
            "RetryFailedContent",
            RETRY_FAILED_CONTENT,
            {"input": _variables(request)},
        )
        result = IngestionResult.model_validate(_root(data, "retryFailedContent"))
        return await self._finish_ingestion(result, options)

    async def wait_until_done(
        self,
        content_id: str,
        timeout: float = 300.0,
        poll_interval: float = 2.0,
    ) -> ContentStatus:
        """Poll until content succeeds, fails, or reaches the client deadline asynchronously.

        Args:
            content_id: Content identifier.
            timeout: Maximum client-side wait in seconds.
            poll_interval: Delay between status requests in seconds.

        Returns:
            Successful terminal content status.

        Raises:
            pydantic.ValidationError: If polling controls are invalid.
            ContentProcessingError: If processing reaches a failed terminal state.
            PollingTimeoutError: If the monotonic deadline expires.
            ControlTowerError: If a status request fails.

        Examples:
            ```python
            from aegis_controltower import AsyncControlTower

            async with AsyncControlTower() as client:
                status = await client.content.wait_until_done("content-id")
            ```
        """
        self._ensure_open()
        options = PollOptions(
            contentId=content_id,
            timeout=timeout,
            pollInterval=poll_interval,
        )
        deadline = self._monotonic() + options.timeout
        first_request = True
        while first_request or self._monotonic() < deadline:
            first_request = False
            status = await self.status(options.content_id)
            if _is_failed(status):
                raise _processing_error(status)
            if status.done:
                return status
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                break
            await self._sleep(min(options.poll_interval, remaining))
        raise PollingTimeoutError(
            "Content processing did not finish before the polling deadline",
            details={"contentId": options.content_id, "timeout": options.timeout},
        )

    async def _finish_ingestion(self, result: IngestionResult, options: WaitOptions) -> Content:
        content_id = _content_id(result)
        if options.wait:
            await self.wait_until_done(content_id, timeout=options.timeout)
        return await self.get(content_id)


__all__ = ["AsyncContentResource", "ContentResource"]
