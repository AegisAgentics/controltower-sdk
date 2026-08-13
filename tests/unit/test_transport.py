from __future__ import annotations

import io
import json
from typing import Any

import httpx
import pytest
import respx

from aegis_controltower import (
    AuthenticationError,
    ClientConfig,
    RateLimitError,
    RequestError,
    RetryPolicy,
    ServerError,
    ValidationError,
    __version__,
)
from aegis_controltower._transport import AsyncGraphQLTransport, GraphQLTransport

API_KEY = "aegis_sdk_transport_secret"
ENDPOINT = "https://controltower.example/v1/sdk/graphql"
SUCCESS = {"data": {"me": {"userId": "user-1"}}}


def config(*, attempts: int = 3) -> ClientConfig:
    return ClientConfig(
        api_key=API_KEY,
        base_url="https://controltower.example",
        retry_policy=RetryPolicy(total_attempts=attempts),
    )


def graphql_error(
    code: str,
    *,
    message: str = "Safe failure",
    request_id: str = "request-error",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    extensions: dict[str, Any] = {"code": code, "requestId": request_id}
    if details is not None:
        extensions["details"] = details
    return {"errors": [{"message": message, "extensions": extensions}]}


@respx.mock
def test_sync_execute_sends_protocol_headers_and_graphql_payload() -> None:
    route = respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json=SUCCESS,
            headers={"X-Request-ID": "request-response"},
        )
    )

    with GraphQLTransport(config()) as transport:
        result = transport.execute(
            "CurrentIdentity",
            "query CurrentIdentity { me { userId } }",
            {"includeExpiry": False},
        )
        last_request_id = transport.last_request_id

    request = route.calls.last.request
    assert result == {"me": {"userId": "user-1"}}
    assert request.url == ENDPOINT
    assert request.headers["Authorization"] == f"Bearer {API_KEY}"
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["User-Agent"] == f"aegis-controltower-python/{__version__}"
    assert request.headers["X-Request-ID"]
    assert request.content
    assert json.loads(request.content) == {
        "operationName": "CurrentIdentity",
        "query": "query CurrentIdentity { me { userId } }",
        "variables": {"includeExpiry": False},
    }
    assert last_request_id == "request-response"


@respx.mock
def test_graphql_partial_data_with_errors_is_a_failure() -> None:
    payload = graphql_error("VALIDATION_FAILED", details={"field": "name"})
    payload["data"] = {"createCollection": {"id": "must-not-return"}}
    respx.post(ENDPOINT).mock(return_value=httpx.Response(422, json=payload))

    with GraphQLTransport(config()) as transport:
        with pytest.raises(ValidationError) as raised:
            transport.execute(
                "CreateCollection",
                "mutation CreateCollection { createCollection(input: {}) { id } }",
                {},
            )
        last_request_id = transport.last_request_id

    assert raised.value.request_id == "request-error"
    assert raised.value.details == {"field": "name"}
    assert last_request_id == "request-error"


@respx.mock
def test_malformed_json_is_a_safe_request_error() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            text="<html>gateway output</html>",
            headers={"X-Request-ID": "request-malformed"},
        )
    )

    with GraphQLTransport(config()) as transport:
        with pytest.raises(RequestError) as raised:
            transport.execute("Me", "query Me { me { userId } }", {})

    assert raised.value.request_id == "request-malformed"
    assert "gateway output" not in str(raised.value)


@respx.mock
def test_timeout_is_mapped_without_retry() -> None:
    route = respx.post(ENDPOINT).mock(side_effect=httpx.ReadTimeout("socket took too long"))

    with GraphQLTransport(config()) as transport:
        with pytest.raises(RequestError, match="timed out") as raised:
            transport.execute("Me", "query Me { me { userId } }", {})

    assert route.call_count == 1
    assert "socket took too long" not in str(raised.value)


@respx.mock
def test_query_retries_retryable_status_with_retry_after_header() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(
                503,
                json=graphql_error("SERVICE_UNAVAILABLE"),
                headers={"Retry-After": "2.25"},
            ),
            httpx.Response(200, json=SUCCESS),
        ]
    )
    delays: list[float] = []

    with GraphQLTransport(config(), sleep=delays.append) as transport:
        result = transport.execute("Me", "query Me { me { userId } }", {})

    assert result == SUCCESS["data"]
    assert route.call_count == 2
    assert delays == [2.25]
    assert (
        route.calls[0].request.headers["X-Request-ID"]
        == route.calls[1].request.headers["X-Request-ID"]
    )


@respx.mock
def test_rate_limit_retry_honors_graphql_retry_after_detail() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(
                429,
                json=graphql_error("RATE_LIMITED", details={"retryAfter": 1.75}),
            ),
            httpx.Response(200, json=SUCCESS),
        ]
    )
    delays: list[float] = []

    with GraphQLTransport(config(), sleep=delays.append) as transport:
        transport.execute("Me", "query Me { me { userId } }", {})

    assert route.call_count == 2
    assert delays == [1.75]


@respx.mock
def test_exhausted_rate_limit_exposes_retry_after() -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            429,
            json=graphql_error("RATE_LIMITED", details={"retryAfter": 1.25}),
            headers={"Retry-After": "2.0"},
        )
    )

    with GraphQLTransport(config(attempts=1)) as transport:
        with pytest.raises(RateLimitError) as raised:
            transport.execute("Me", "query Me { me { userId } }", {})

    assert raised.value.retry_after == 2.0


@respx.mock
def test_connection_failure_is_retried_for_query() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.ConnectError("connection refused"),
            httpx.Response(200, json=SUCCESS),
        ]
    )
    delays: list[float] = []

    with GraphQLTransport(config(), sleep=delays.append) as transport:
        result = transport.execute("Me", "query Me { me { userId } }", {})

    assert result == SUCCESS["data"]
    assert route.call_count == 2
    assert delays == [0.5]


@respx.mock
def test_connection_timeout_is_retried_for_query_but_read_timeout_is_not() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.ConnectTimeout("connection establishment timed out"),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        assert transport.execute("Me", "query Me { me { userId } }", {}) == SUCCESS["data"]

    assert route.call_count == 2

    respx.reset()
    read_route = respx.post(ENDPOINT).mock(side_effect=httpx.ReadTimeout("read timed out"))
    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        with pytest.raises(RequestError, match="timed out"):
            transport.execute("Me", "query Me { me { userId } }", {})

    assert read_route.call_count == 1


@respx.mock
def test_non_idempotent_mutation_does_not_retry() -> None:
    route = respx.post(ENDPOINT).mock(
        return_value=httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE"))
    )

    with GraphQLTransport(config()) as transport:
        with pytest.raises(ServerError):
            transport.execute(
                "CreateCollection",
                "mutation CreateCollection { createCollection(input: {}) { id } }",
                {"input": {"name": "No retry", "idempotencyKey": "irrelevant"}},
            )

    assert route.call_count == 1


@pytest.mark.parametrize(
    "query",
    [
        "mutation CreateCollection { createCollection(input: {}) { id } } "
        "# addGroupMember(input: $input)",
        'mutation CreateCollection { createCollection(input: {name: "addGroupMember("}) { id } }',
    ],
)
@respx.mock
def test_idempotent_field_names_outside_root_selection_do_not_enable_retry(query: str) -> None:
    route = respx.post(ENDPOINT).mock(
        return_value=httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE"))
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        with pytest.raises(ServerError):
            transport.execute("CreateCollection", query, {})

    assert route.call_count == 1


@pytest.mark.parametrize("field", ["addGroupMember", "removeGroupMember"])
@respx.mock
def test_documented_idempotent_mutations_are_retried(field: str) -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json={"data": {field: True}}),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        result = transport.execute(
            "MembershipChange",
            f"mutation MembershipChange {{ {field}(input: $input) }}",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
        )

    assert result == {field: True}
    assert route.call_count == 2


@respx.mock
def test_ingestion_mutation_retries_only_with_stable_idempotency_key() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json={"data": {"ingestText": {"accepted": True}}}),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        result = transport.execute(
            "IngestText",
            "mutation IngestText($input: IngestTextInput!) "
            "{ ingestText(input: $input) { accepted } }",
            {
                "input": {
                    "collectionId": "collection-1",
                    "text": "stable body",
                    "idempotencyKey": "caller-stable-key",
                }
            },
        )

    assert result == {"ingestText": {"accepted": True}}
    assert route.call_count == 2


@respx.mock
def test_ingestion_retry_rejects_nested_unrelated_idempotency_key() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        with pytest.raises(ServerError):
            transport.execute(
                "IngestText",
                "mutation IngestText { ingestText(input: $input) { accepted } }",
                {
                    "input": {
                        "collectionId": "collection-1",
                        "text": "body",
                        "metadata": {"idempotencyKey": "unrelated-nested-key"},
                    }
                },
            )

    assert route.call_count == 1


@respx.mock
@pytest.mark.parametrize(
    "query",
    [
        "mutation IngestText { ingestText(input: $input, input: $other) { accepted } }",
        "mutation IngestText { ingestText(input: $input, malformed:) { accepted } }",
    ],
)
def test_sync_ingestion_retry_rejects_duplicate_or_malformed_trailing_arguments(query: str) -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        with pytest.raises(ServerError):
            transport.execute(
                "IngestText",
                query,
                {
                    "input": {"idempotencyKey": "stable-key"},
                    "other": {"idempotencyKey": "other-key"},
                },
            )

    assert route.call_count == 1


@respx.mock
def test_malformed_nested_selection_is_nonretryable() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        with pytest.raises(ServerError):
            transport.execute(
                "IngestText",
                "mutation IngestText { ingestText(input: $input) { accepted::status } }",
                {"input": {"idempotencyKey": "stable-key"}},
            )

    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_async_ingestion_retry_rejects_nested_unrelated_idempotency_key() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    async def sleep(_: float) -> None:
        return None

    async with AsyncGraphQLTransport(config(), sleep=sleep) as transport:
        with pytest.raises(ServerError):
            await transport.execute(
                "IngestUri",
                "mutation IngestUri { ingestUri(input: $input) { accepted } }",
                {
                    "input": {
                        "collectionId": "collection-1",
                        "url": "https://example.test",
                        "metadata": {"idempotencyKey": "unrelated-nested-key"},
                    }
                },
            )

    assert route.call_count == 1


@pytest.mark.asyncio
@respx.mock
@pytest.mark.parametrize(
    "query",
    [
        "mutation IngestUri { ingestUri(input: $input, input: $other) { accepted } }",
        "mutation IngestUri { ingestUri(input: $input, malformed:) { accepted } }",
    ],
)
async def test_async_ingestion_retry_rejects_duplicate_or_malformed_trailing_arguments(
    query: str,
) -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    async def sleep(_: float) -> None:
        return None

    async with AsyncGraphQLTransport(config(), sleep=sleep) as transport:
        with pytest.raises(ServerError):
            await transport.execute(
                "IngestUri",
                query,
                {
                    "input": {"idempotencyKey": "stable-key"},
                    "other": {"idempotencyKey": "other-key"},
                },
            )

    assert route.call_count == 1


@pytest.mark.parametrize(
    ("operation_name", "query", "variables", "expected_calls"),
    [
        (
            "SafeMembership",
            "mutation SafeMembership { alias: addGroupMember(input: $input) @skip(if: false) }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
            2,
        ),
        (
            "UnsafeMixed",
            "mutation UnsafeMixed { addGroupMember(input: $input) "
            "createCollection(input: $new) { id } }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}, "new": {"name": "x"}},
            1,
        ),
        (
            "UnsafeFragment",
            "mutation UnsafeFragment { ...MembershipFields } "
            "fragment MembershipFields on Mutation { addGroupMember(input: $input) }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
            1,
        ),
        (
            "SafeMembership",
            "query ReadOnly { me { userId } } "
            "mutation SafeMembership { addGroupMember(input: $input) }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
            2,
        ),
        (
            "MissingOperation",
            "mutation SafeMembership { addGroupMember(input: $input) }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
            1,
        ),
        (
            "IngestText",
            "mutation IngestText { ingestText(input: $input) { accepted } }",
            {"input": {"collectionId": "collection-1", "text": "body", "idempotencyKey": ""}},
            1,
        ),
    ],
)
@respx.mock
def test_sync_retry_classifier_selects_only_the_exact_safe_operation(
    operation_name: str,
    query: str,
    variables: dict[str, Any],
    expected_calls: int,
) -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    with GraphQLTransport(config(), sleep=lambda _: None) as transport:
        if expected_calls == 1:
            with pytest.raises(ServerError):
                transport.execute(operation_name, query, variables)
        else:
            assert transport.execute(operation_name, query, variables) == SUCCESS["data"]

    assert route.call_count == expected_calls


@respx.mock
def test_authentication_error_redacts_response_and_request_secrets() -> None:
    upload_token = "delegated-upload-secret"
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            401,
            json=graphql_error(
                "SDK_API_KEY_INVALID",
                message=f"Authorization: Bearer {API_KEY}; upload token {upload_token}",
                details={"apiKey": API_KEY, "uploadToken": upload_token},
            ),
        )
    )

    with GraphQLTransport(config()) as transport:
        with pytest.raises(AuthenticationError) as raised:
            transport.execute("Me", "query Me { me { userId } }", {})

    rendered = f"{raised.value!s} {raised.value!r}"
    assert API_KEY not in rendered
    assert upload_token not in rendered


class GuardedStream(io.BytesIO):
    def __init__(self, data: bytes) -> None:
        super().__init__(data)
        self.read_sizes: list[int] = []

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            raise AssertionError("transport attempted an unbounded read")
        self.read_sizes.append(size)
        return super().read(size)


@respx.mock
def test_sync_upload_streams_bounded_chunks_and_uses_delegated_token() -> None:
    body = b"a" * 150_000
    stream = GuardedStream(body)
    token = "delegated-upload-token"

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {token}"
        assert request.headers["Content-Length"] == str(len(body))
        assert request.headers["Content-Type"] == "application/octet-stream"
        assert request.content == body
        return httpx.Response(
            201,
            json={
                "status": "uploaded",
                "code": "UPLOAD_COMPLETED",
                "message": "Upload completed",
                "fileRef": "aegis-object://bucket/upload-1",
                "sha256": "sha256:" + "a" * 64,
                "size": len(body),
                "fileName": "payload.bin",
                "mimeType": "application/octet-stream",
            },
        )

    respx.put("https://uploads.example/session-1").mock(side_effect=respond)

    with GraphQLTransport(config()) as transport:
        result = transport.upload(
            "https://uploads.example/session-1",
            token,
            stream,
            len(body),
            "application/octet-stream",
        )

    assert result == {
        "status": "uploaded",
        "code": "UPLOAD_COMPLETED",
        "message": "Upload completed",
        "fileRef": "aegis-object://bucket/upload-1",
        "sha256": "sha256:" + "a" * 64,
        "size": len(body),
        "fileName": "payload.bin",
        "mimeType": "application/octet-stream",
    }
    assert len(stream.read_sizes) >= 3
    assert max(stream.read_sizes) <= 64 * 1024


def test_sync_context_manager_closes_injected_http_client() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=SUCCESS))
    )

    with GraphQLTransport(config(), client=client):
        assert not client.is_closed

    assert client.is_closed


@pytest.mark.asyncio
@respx.mock
async def test_async_execute_matches_sync_protocol_and_result() -> None:
    route = respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json=SUCCESS,
            headers={"X-Request-ID": "async-response-request"},
        )
    )

    async with AsyncGraphQLTransport(config()) as transport:
        result = await transport.execute("Me", "query Me { me { userId } }", {})
        last_request_id = transport.last_request_id

    request = route.calls.last.request
    assert result == SUCCESS["data"]
    assert request.headers["Authorization"] == f"Bearer {API_KEY}"
    assert request.headers["User-Agent"] == f"aegis-controltower-python/{__version__}"
    assert json.loads(request.content)["operationName"] == "Me"
    assert last_request_id == "async-response-request"


@pytest.mark.asyncio
@respx.mock
async def test_async_transport_retries_and_maps_partial_graphql_errors() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(502, text="upstream unavailable"),
            httpx.Response(
                422,
                json={
                    "data": {"createCollection": None},
                    **graphql_error("VALIDATION_FAILED", request_id="async-error"),
                },
            ),
        ]
    )
    delays: list[float] = []

    async def sleep(delay: float) -> None:
        delays.append(delay)

    async with AsyncGraphQLTransport(config(), sleep=sleep) as transport:
        with pytest.raises(ValidationError) as raised:
            await transport.execute("Me", "query Me { me { userId } }", {})

    assert route.call_count == 2
    assert delays == [0.5]
    assert raised.value.request_id == "async-error"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation_name", "query", "variables", "expected_calls"),
    [
        (
            "SafeMembership",
            "mutation SafeMembership { alias: removeGroupMember(input: $input) "
            "@include(if: true) }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
            2,
        ),
        (
            "UnsafeMixed",
            "mutation UnsafeMixed { removeGroupMember(input: $input) deleteGroup(input: $delete) }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}, "delete": {"id": "g"}},
            1,
        ),
        (
            "UnsafeFragment",
            "mutation UnsafeFragment { ... on Mutation { removeGroupMember(input: $input) } }",
            {"input": {"groupId": "group-1", "memberUserId": "user-1"}},
            1,
        ),
        (
            "SelectedQuery",
            "mutation Dangerous { createCollection(input: $new) { id } } "
            "query SelectedQuery { me { userId } }",
            {"new": {"name": "x"}},
            2,
        ),
        (
            "IngestUri",
            "mutation IngestUri { ingestUri(input: $input) { accepted } }",
            {
                "input": {
                    "collectionId": "collection-1",
                    "url": "https://example.test",
                    "idempotencyKey": "stable",
                }
            },
            2,
        ),
    ],
)
@respx.mock
async def test_async_retry_classifier_selects_only_the_exact_safe_operation(
    operation_name: str,
    query: str,
    variables: dict[str, Any],
    expected_calls: int,
) -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.Response(503, json=graphql_error("SERVICE_UNAVAILABLE")),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    async def sleep(_: float) -> None:
        return None

    async with AsyncGraphQLTransport(config(), sleep=sleep) as transport:
        if expected_calls == 1:
            with pytest.raises(ServerError):
                await transport.execute(operation_name, query, variables)
        else:
            assert await transport.execute(operation_name, query, variables) == SUCCESS["data"]

    assert route.call_count == expected_calls


@pytest.mark.asyncio
@respx.mock
async def test_async_connect_timeout_retries_but_read_timeout_is_terminal() -> None:
    route = respx.post(ENDPOINT).mock(
        side_effect=[
            httpx.ConnectTimeout("connection establishment timed out"),
            httpx.Response(200, json=SUCCESS),
        ]
    )

    async def sleep(_: float) -> None:
        return None

    async with AsyncGraphQLTransport(config(), sleep=sleep) as transport:
        assert await transport.execute("Me", "query Me { me { userId } }", {}) == SUCCESS["data"]

    assert route.call_count == 2

    respx.reset()
    read_route = respx.post(ENDPOINT).mock(side_effect=httpx.ReadTimeout("read timed out"))
    async with AsyncGraphQLTransport(config(), sleep=sleep) as transport:
        with pytest.raises(RequestError, match="timed out"):
            await transport.execute("Me", "query Me { me { userId } }", {})

    assert read_route.call_count == 1


@pytest.mark.asyncio
@respx.mock
async def test_async_exhausted_server_error_never_contains_response_body() -> None:
    respx.post(ENDPOINT).mock(return_value=httpx.Response(504, text=f"gateway leaked {API_KEY}"))

    async with AsyncGraphQLTransport(config(attempts=1)) as transport:
        with pytest.raises(ServerError) as raised:
            await transport.execute("Me", "query Me { me { userId } }", {})

    assert API_KEY not in f"{raised.value!s} {raised.value!r}"


@pytest.mark.asyncio
@respx.mock
async def test_async_upload_streams_bounded_chunks() -> None:
    body = b"b" * 140_000
    stream = GuardedStream(body)

    async def respond(request: httpx.Request) -> httpx.Response:
        assert request.content == body
        assert request.headers["Authorization"] == "Bearer async-upload-token"
        return httpx.Response(
            200,
            json={
                "status": "uploaded",
                "code": "UPLOAD_COMPLETED",
                "message": "Upload completed",
                "fileRef": "aegis-object://bucket/upload-async",
                "sha256": "sha256:" + "b" * 64,
                "size": len(body),
                "fileName": "payload.bin",
                "mimeType": "application/octet-stream",
            },
        )

    respx.put("https://uploads.example/session-async").mock(side_effect=respond)

    async with AsyncGraphQLTransport(config()) as transport:
        result = await transport.upload(
            "https://uploads.example/session-async",
            "async-upload-token",
            stream,
            len(body),
            "application/octet-stream",
        )

    assert result["fileRef"] == "aegis-object://bucket/upload-async"
    assert len(stream.read_sizes) >= 3
    assert max(stream.read_sizes) <= 64 * 1024


@pytest.mark.asyncio
async def test_async_context_manager_closes_injected_http_client() -> None:
    async def respond(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=SUCCESS)

    client = httpx.AsyncClient(transport=httpx.MockTransport(respond))

    async with AsyncGraphQLTransport(config(), client=client):
        assert not client.is_closed

    assert client.is_closed
