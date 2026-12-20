"""Original download tests through the public sync and async clients."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
from types import SimpleNamespace

import httpx
import pytest
import respx

import aegis_controltower as sdk
from aegis_controltower import _connector_transport

GATEWAY = "https://gateway.example"
ROUTE = f"{GATEWAY}/v1/agent/tools/context_hub.get_content_original/execute"
KEY = "agk_test_original_read"
IDENTITY = ("org-original", "collection-one", "content-one", "révision:v2")
ARGUMENTS = dict(
    zip(("organizationId", "collectionId", "contentId", "sourceRevision"), IDENTITY, strict=True)
)


def _result(data: bytes, **changes: object) -> httpx.Response:
    original = {
        **ARGUMENTS,
        "fileName": "exact.xlsx",
        "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "sizeBytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "offset": None,
        "dataBase64": None,
        "eof": None,
        **changes,
    }
    return httpx.Response(
        200,
        json={
            "success": True,
            "result": {
                "isError": False,
                "content": [{"type": "text", "text": "ContextHub operation completed."}],
                "structuredContent": {"code": "OK", "original": original},
            },
        },
    )


def _serve(data: bytes, requested_ranges: list[int]):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        body = json.loads(request.content)
        assert set(body) == {"arguments"}
        args = body["arguments"]
        assert {key: args[key] for key in ARGUMENTS} == ARGUMENTS
        if "offset" not in args:
            assert args == ARGUMENTS
            return _result(data)
        offset, length = args["offset"], args["length"]
        requested_ranges.append(offset)
        chunk = data[offset : offset + length]
        return _result(
            data,
            offset=offset,
            dataBase64=base64.b64encode(chunk).decode("ascii"),
            eof=offset + len(chunk) == len(data),
        )

    return handler


@respx.mock
@pytest.mark.parametrize("data", [b"PK\x03\x04exact retained bytes", b""])
def test_original_metadata_and_sync_ranges(data: bytes) -> None:
    offsets: list[int] = []
    respx.post(ROUTE).mock(side_effect=_serve(data, offsets))
    with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY, connector_transport="mcp") as c:
        metadata = c.content.original(*IDENTITY)
        assert isinstance(metadata, sdk.ContentOriginal)
        assert metadata.source_revision == IDENTITY[-1]
        assert metadata.size_bytes == len(data)
        assert metadata.sha256 == hashlib.sha256(data).hexdigest()
        assert b"".join(c.content.iter_original(*IDENTITY, chunk_size=7)) == data
    assert offsets == (list(range(0, len(data), 7)) or [0])


@respx.mock
@pytest.mark.asyncio
async def test_async_ranges_reauthorize_every_chunk() -> None:
    data = b"0123456789"
    offsets: list[int] = []
    respx.post(ROUTE).mock(side_effect=_serve(data, offsets))
    async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as c:
        assert (await c.content.original(*IDENTITY)).file_name == "exact.xlsx"
        chunks = [chunk async for chunk in c.content.iter_original(*IDENTITY, chunk_size=4)]
    assert chunks == [b"0123", b"4567", b"89"]
    assert offsets == [0, 4, 8]


@respx.mock
@pytest.mark.parametrize(
    "change",
    [
        {"offset": 1},
        {"sourceRevision": "wrong"},
        {"fileName": "updated.xlsx"},
        {"sizeBytes": 3},
        {"eof": False},
        {"dataBase64": "aGk"},
        {"dataBase64": "aGkA"},
        {"dataBase64": "bm8="},
    ],
)
def test_iterator_rejects_changed_descriptor_invalid_range_or_damaged_bytes(
    change: dict[str, object],
) -> None:
    chunk = {"offset": 0, "dataBase64": "aGk=", "eof": True} | change
    respx.post(ROUTE).mock(side_effect=[_result(b"hi"), _result(b"hi", **chunk)])
    with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as c:
        with pytest.raises(sdk.RequestError) as exc:
            next(c.content.iter_original(*IDENTITY))
    assert exc.value.code == "ORIGINAL_UNAVAILABLE"


@respx.mock
@pytest.mark.parametrize("chunk_size", [0, 262145, True, 4.0])
def test_invalid_chunk_size_fails_before_network(chunk_size: int) -> None:
    route = respx.post(ROUTE)
    with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as c:
        with pytest.raises(sdk.RequestError) as exc:
            next(c.content.iter_original(*IDENTITY, chunk_size=chunk_size))
    assert exc.value.code == "ORIGINAL_INVALID_INPUT"
    assert not route.called


@respx.mock
@pytest.mark.parametrize(
    ("status", "wire", "error", "code"),
    [
        (401, {"error": "invalid_agent_key"}, sdk.AuthenticationError, "ORIGINAL_AUTH_REQUIRED"),
        (
            200,
            {"code": "ORIGINAL_AUTH_REQUIRED"},
            sdk.AuthenticationError,
            "ORIGINAL_AUTH_REQUIRED",
        ),
        (200, {"code": "ORIGINAL_NOT_FOUND"}, sdk.RequestError, "ORIGINAL_NOT_FOUND"),
        (
            200,
            {"code": "ORIGINAL_REVISION_UNAVAILABLE"},
            sdk.RequestError,
            "ORIGINAL_REVISION_UNAVAILABLE",
        ),
    ],
)
def test_stable_original_errors_use_existing_hierarchy(status, wire, error, code) -> None:
    respx.post(ROUTE).mock(return_value=httpx.Response(status, json={"success": False, **wire}))
    with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as c:
        with pytest.raises(error) as exc:
            c.content.original(*IDENTITY)
    assert exc.value.code == code


class _OriginalResponseStream(httpx.SyncByteStream, httpx.AsyncByteStream):
    def __init__(self, wire: bytes) -> None:
        self.wire = wire
        self.chunks_read = 0
        self.closed = False

    def __iter__(self):
        for start in range(0, len(self.wire), 8191):
            self.chunks_read += 1
            yield self.wire[start : start + 8191]

    async def __aiter__(self):
        for chunk in self:
            yield chunk

    def close(self) -> None:
        self.closed = True

    async def aclose(self) -> None:
        self.close()


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize(
    ("encoding", "status", "error", "code"),
    [
        ("gzip", 200, sdk.RequestError, "ORIGINAL_UNAVAILABLE"),
        ("GZip", 200, sdk.RequestError, "ORIGINAL_UNAVAILABLE"),
        ("identity, gzip", 200, sdk.RequestError, "ORIGINAL_UNAVAILABLE"),
        ("gzip", 401, sdk.AuthenticationError, "ORIGINAL_AUTH_REQUIRED"),
    ],
)
async def test_original_rejects_encoded_response_before_body(
    async_client,
    encoding,
    status,
    error,
    code,
) -> None:
    stream = _OriginalResponseStream(gzip.compress(_result(b"exact").content))
    route = respx.post(ROUTE).mock(
        return_value=httpx.Response(
            status,
            headers={"Content-Type": "application/json", "Content-Encoding": encoding},
            stream=stream,
        )
    )

    with pytest.raises(error) as exc:
        if async_client:
            async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                await client.content.original(*IDENTITY)
        else:
            with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                client.content.original(*IDENTITY)

    assert exc.value.code == code
    assert stream.chunks_read == 0
    assert stream.closed
    assert route.calls.last.request.headers["accept-encoding"] == "identity"


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True], ids=["sync", "async"])
async def test_original_normalizes_json_recursion_error(
    async_client: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wire = b'{"success": true}'
    stream = _OriginalResponseStream(wire)
    route = respx.post(ROUTE).mock(
        return_value=httpx.Response(
            200,
            headers={"Content-Type": "application/json", "Content-Encoding": "identity"},
            stream=stream,
        )
    )

    def fail_to_decode(body: bytearray) -> None:
        assert isinstance(body, bytearray)
        assert body == wire
        raise RecursionError("simulated JSON decoder recursion failure")

    monkeypatch.setattr(_connector_transport, "json", SimpleNamespace(loads=fail_to_decode))

    with pytest.raises(sdk.RequestError) as exc:
        if async_client:
            async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                await client.content.original(*IDENTITY)
        else:
            with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                client.content.original(*IDENTITY)

    assert exc.value.code == "ORIGINAL_UNAVAILABLE"
    assert exc.value.status_code == 200
    assert stream.chunks_read == 1 and stream.closed
    assert route.calls.last.request.headers["accept-encoding"] == "identity"


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True], ids=["sync", "async"])
async def test_original_maximum_range_fits_the_bounded_transport(async_client) -> None:
    data = bytes(262144)
    offsets: list[int] = []
    streams: list[_OriginalResponseStream] = []
    serve = _serve(data, offsets)

    def fragmented_response(request):
        assert request.headers["accept-encoding"] == "identity"
        response = serve(request)
        if not offsets:
            return response
        stream = _OriginalResponseStream(response.content)
        streams.append(stream)
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json", "Content-Encoding": "iDeNtItY"},
            stream=stream,
        )

    respx.post(ROUTE).mock(side_effect=fragmented_response)
    if async_client:
        async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
            assert [chunk async for chunk in client.content.iter_original(*IDENTITY)] == [data]
    else:
        with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
            assert list(client.content.iter_original(*IDENTITY)) == [data]
    assert offsets == [0]
    assert len(streams) == 1
    assert streams[0].chunks_read > 1 and streams[0].closed


@respx.mock
@pytest.mark.parametrize(
    "result",
    [
        {},
        {"isError": False, "structuredContent": {"code": "OK", "original": {}}},
        {"isError": True, "structuredContent": {"code": "OK", "original": {}}},
        {"isError": False, "structuredContent": {"code": "OK", "padding": "x" * 524288}},
    ],
)
def test_original_rejects_malformed_or_oversized_success(result) -> None:
    respx.post(ROUTE).mock(
        return_value=httpx.Response(200, json={"success": True, "result": result})
    )
    with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as c:
        with pytest.raises(sdk.RequestError) as exc:
            list(c.content.iter_original(*IDENTITY))
    assert exc.value.code == "ORIGINAL_UNAVAILABLE"


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True])
@pytest.mark.parametrize("offset,length", [(3, 4), (8, 10), (10, 1), (0, 262144)])
async def test_public_single_range(async_client: bool, offset: int, length: int) -> None:
    data = b"0123456789" if length != 262144 else b"x" * 262144
    offsets: list[int] = []
    route = respx.post(ROUTE).mock(side_effect=_serve(data, offsets))
    if async_client:
        async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
            result = await client.content.original_range(*IDENTITY, offset=offset, length=length)
    else:
        with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
            result = client.content.original_range(*IDENTITY, offset=offset, length=length)
    assert isinstance(result, sdk.ContentOriginalRange)
    assert result.descriptor.source_revision == IDENTITY[-1]
    assert result.offset == offset
    assert result.data == data[offset : offset + length]
    assert result.eof is (offset + len(result.data) == len(data))
    assert offsets == [offset] and route.call_count == 1


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True])
@pytest.mark.parametrize(
    "offset,length", [(-1, 1), (True, 1), (0, 0), (0, True), (0, 262145), (2**31, 1)]
)
async def test_public_single_range_invalid_input(
    async_client: bool, offset: int, length: int
) -> None:
    route = respx.post(ROUTE).mock(side_effect=_serve(b"data", []))
    with pytest.raises(sdk.RequestError) as error:
        if async_client:
            async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                await client.content.original_range(*IDENTITY, offset=offset, length=length)
        else:
            with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                client.content.original_range(*IDENTITY, offset=offset, length=length)
    assert error.value.code == "ORIGINAL_INVALID_INPUT"
    assert route.call_count == 0


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True])
@pytest.mark.parametrize(
    "changes",
    [
        {"sourceRevision": "other"},
        {"offset": 0},
        {"sizeBytes": -1},
        {"dataBase64": "!!!"},
        {"eof": True},
        {"dataBase64": "YWJj"},
    ],
)
async def test_public_single_range_rejects_malformed(async_client: bool, changes: dict) -> None:
    respx.post(ROUTE).mock(
        return_value=_result(
            b"0123456789", **{"offset": 3, "dataBase64": "MzQ1Ng==", "eof": False, **changes}
        )
    )
    with pytest.raises(sdk.RequestError) as error:
        if async_client:
            async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                await client.content.original_range(*IDENTITY, offset=3, length=4)
        else:
            with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                client.content.original_range(*IDENTITY, offset=3, length=4)
    assert error.value.code == "ORIGINAL_UNAVAILABLE"


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True])
async def test_single_range_auth_denied(async_client: bool) -> None:
    route = respx.post(ROUTE).mock(return_value=httpx.Response(401, json={"detail": "denied"}))
    with pytest.raises(sdk.AuthenticationError) as error:
        if async_client:
            async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                await client.content.original_range(*IDENTITY, offset=0, length=4)
        else:
            with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
                client.content.original_range(*IDENTITY, offset=0, length=4)
    assert error.value.code == "ORIGINAL_AUTH_REQUIRED"
    assert route.call_count == 1


@respx.mock
@pytest.mark.parametrize("data", [b"", b"whole file"])
def test_single_range_full_object_verifies_hash(data: bytes) -> None:
    respx.post(ROUTE).mock(
        return_value=_result(
            data, offset=0, dataBase64=base64.b64encode(data).decode(), eof=True, sha256="0" * 64
        )
    )
    with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
        with pytest.raises(sdk.RequestError) as error:
            client.content.original_range(*IDENTITY, offset=0, length=262144)
    assert error.value.code == "ORIGINAL_UNAVAILABLE"


@respx.mock
@pytest.mark.asyncio
@pytest.mark.parametrize("async_client", [False, True])
async def test_single_range_empty_original(async_client: bool) -> None:
    route = respx.post(ROUTE).mock(side_effect=_serve(b"", []))
    if async_client:
        async with sdk.AsyncControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
            result = await client.content.original_range(*IDENTITY, offset=0, length=1)
    else:
        with sdk.ControlTower(agent_api_key=KEY, gateway_url=GATEWAY) as client:
            result = client.content.original_range(*IDENTITY, offset=0, length=1)
    assert result.data == b"" and result.eof is True
    assert result.descriptor.size_bytes == 0
    assert result.descriptor.sha256 == hashlib.sha256(b"").hexdigest()
    assert route.call_count == 1
