"""Validation for the exact retained-original agent capability."""

from __future__ import annotations

import base64
import binascii
import hashlib
from collections.abc import Mapping
from typing import Any, NoReturn

from pydantic import ValidationError

from .._types import JsonValue
from ..exceptions import AuthenticationError, RequestError
from ..models.content import ContentOriginal, ContentOriginalRange

CAPABILITY = "context_hub.get_content_original"
MAX_CHUNK_BYTES = 262_144
MAX_RESPONSE_BYTES = 524_288
_ID_FIELDS = ("organizationId", "collectionId", "contentId", "sourceRevision")
_RANGE_FIELDS = ("offset", "dataBase64", "eof")


def original_arguments(
    organization_id: str, collection_id: str, content_id: str, source_revision: str
) -> dict[str, JsonValue]:
    """Build a closed machine request while preserving opaque revision text."""
    identifiers = (organization_id, collection_id, content_id, source_revision)
    for value in identifiers:
        if not isinstance(value, str) or not 1 <= len(value) <= 1024 or value != value.strip():
            raise RequestError("Invalid original identifier", code="ORIGINAL_INVALID_INPUT")
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise RequestError(
                "Invalid original identifier", code="ORIGINAL_INVALID_INPUT"
            ) from None
    return dict(zip(_ID_FIELDS, identifiers, strict=True))


def check_chunk_size(value: int) -> None:
    """Reject invalid range lengths before the first request."""
    if type(value) is not int or not 1 <= value <= MAX_CHUNK_BYTES:
        raise RequestError("Invalid original chunk size", code="ORIGINAL_INVALID_INPUT")


def original_transport_error(error: RequestError | AuthenticationError) -> NoReturn:
    """Fill in original-specific codes for failures outside the tool handler."""
    if error.code is not None:
        raise error
    auth = isinstance(error, AuthenticationError)
    error_type = AuthenticationError if auth else RequestError
    raise error_type(
        str(error),
        code="ORIGINAL_AUTH_REQUIRED" if auth else "ORIGINAL_UNAVAILABLE",
        request_id=error.request_id,
        status_code=error.status_code,
    ) from None


def _integrity_error() -> RequestError:
    return RequestError(
        "ControlTower returned an inconsistent original", code="ORIGINAL_UNAVAILABLE"
    )


def _parse_result(
    result: Mapping[str, Any], arguments: Mapping[str, JsonValue]
) -> tuple[ContentOriginal, dict[str, Any]]:
    structured = result.get("structuredContent")
    if (
        result.get("isError") is not False
        or not isinstance(structured, dict)
        or structured.get("code") != "OK"
    ):
        raise _integrity_error()
    original = structured.get("original")
    if not isinstance(original, dict) or any(
        original.get(field) != arguments[field] for field in _ID_FIELDS
    ):
        raise _integrity_error()
    if not all(field in original for field in _RANGE_FIELDS):
        raise _integrity_error()
    try:
        descriptor = ContentOriginal.model_validate(original, strict=True)
    except ValidationError:
        raise _integrity_error() from None
    return descriptor, original


def original_descriptor(
    result: Mapping[str, Any], arguments: Mapping[str, JsonValue]
) -> ContentOriginal:
    """Validate a metadata-only result against the requested identity."""
    descriptor, original = _parse_result(result, arguments)
    if any(original[field] is not None for field in _RANGE_FIELDS):
        raise _integrity_error()
    return descriptor


def range_arguments(
    organization_id: str,
    collection_id: str,
    content_id: str,
    source_revision: str,
    *,
    offset: int,
    length: int,
) -> dict[str, JsonValue]:
    """Build one bounded range request, preserving the exact source identity."""
    arguments = original_arguments(organization_id, collection_id, content_id, source_revision)
    check_chunk_size(length)
    if type(offset) is not int or not 0 <= offset <= 2_147_483_647:
        raise RequestError("Invalid original offset", code="ORIGINAL_INVALID_INPUT")
    return {**arguments, "offset": offset, "length": length}


def original_range(
    result: Mapping[str, Any], arguments: Mapping[str, JsonValue]
) -> ContentOriginalRange:
    """Validate one range; verify SHA-256 only when it contains the entire file."""
    descriptor, original = _parse_result(result, arguments)
    offset, length = arguments["offset"], arguments["length"]
    if type(offset) is not int or type(length) is not int or offset > descriptor.size_bytes:
        raise _integrity_error()
    size = min(length, descriptor.size_bytes - offset)
    eof = offset + size == descriptor.size_bytes
    data = original["dataBase64"]
    if (
        type(original["offset"]) is not int
        or original["offset"] != offset
        or original["eof"] is not eof
        or not isinstance(data, str)
        or len(data) != 4 * ((size + 2) // 3)
    ):
        raise _integrity_error()
    try:
        chunk = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        raise _integrity_error() from None
    if len(chunk) != size or base64.b64encode(chunk).decode("ascii") != data:
        raise _integrity_error()
    if offset == 0 and eof and hashlib.sha256(chunk).hexdigest() != descriptor.sha256:
        raise _integrity_error()
    return ContentOriginalRange(descriptor=descriptor, offset=offset, data=chunk, eof=eof)


class OriginalDownload:
    """Verify contiguous bounded ranges against one immutable descriptor."""

    def __init__(
        self, descriptor: ContentOriginal, arguments: dict[str, JsonValue], chunk_size: int
    ) -> None:
        self.descriptor = descriptor
        self.arguments = arguments
        self.chunk_size = chunk_size
        self.offset = 0
        self.done = False
        self._digest = hashlib.sha256()

    def range_arguments(self) -> dict[str, JsonValue]:
        """Build the next range from the number of bytes already verified."""
        return {**self.arguments, "offset": self.offset, "length": self.chunk_size}

    def accept(self, result: Mapping[str, Any]) -> bytes:
        """Validate the returned range before releasing it to the caller."""
        validated = original_range(result, self.range_arguments())
        if validated.descriptor != self.descriptor:
            raise _integrity_error()
        chunk = validated.data
        expected_eof = validated.eof
        self._digest.update(chunk)
        self.offset += len(chunk)
        if expected_eof:
            if self._digest.hexdigest() != self.descriptor.sha256:
                raise _integrity_error()
            self.done = True
        return chunk
