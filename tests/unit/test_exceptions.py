import pytest

from aegis_controltower.exceptions import (
    AuthenticationError,
    ContentProcessingError,
    ControlTowerError,
    NotFoundError,
    PermissionDeniedError,
    PollingTimeoutError,
    RateLimitError,
    RequestError,
    ServerError,
    ValidationError,
    _exception_from_error,
)


@pytest.mark.parametrize(
    ("code", "expected_type"),
    [
        ("SDK_AUTHENTICATION_REQUIRED", AuthenticationError),
        ("SDK_API_KEY_INVALID", AuthenticationError),
        ("SDK_MEMBERSHIP_INACTIVE", PermissionDeniedError),
        ("FORBIDDEN", PermissionDeniedError),
        ("NOT_FOUND", NotFoundError),
        ("VALIDATION_FAILED", ValidationError),
        ("RATE_LIMITED", RateLimitError),
        ("QUERY_LIMIT_EXCEEDED", RequestError),
        ("GRAPHQL_VALIDATION_FAILED", RequestError),
        ("INVALID_REQUEST", RequestError),
        ("OPERATION_NOT_ALLOWED", RequestError),
        ("INTROSPECTION_DISABLED", RequestError),
        ("REQUEST_TOO_LARGE", RequestError),
        ("UNSUPPORTED_MEDIA_TYPE", RequestError),
        ("METHOD_NOT_ALLOWED", RequestError),
        ("SERVICE_UNAVAILABLE", ServerError),
        ("INTERNAL_SERVER_ERROR", ServerError),
        ("RETRIEVAL_PROVIDER_NOT_CONFIGURED", ServerError),
        ("RETRIEVAL_PROVIDER_MISMATCH", ServerError),
        ("RETRIEVAL_PROVIDER_UNAVAILABLE", ServerError),
        ("RETRIEVAL_PROJECTIONS_REQUIRED", ServerError),
        ("VECTOR_RETRIEVAL_UNAVAILABLE", ServerError),
        ("KEYWORD_RETRIEVAL_UNAVAILABLE", ServerError),
        ("OBSERVABLE_RETRIEVAL_UNAVAILABLE", ServerError),
        ("FACT_RETRIEVAL_UNAVAILABLE", ServerError),
    ],
)
def test_stable_server_codes_map_to_exception_hierarchy(
    code: str,
    expected_type: type[ControlTowerError],
) -> None:
    error = _exception_from_error(
        message="Safe server message",
        code=code,
        request_id="request-123",
        status_code=422,
        details={"field": "name"},
    )

    assert type(error) is expected_type
    assert error.code == code
    assert error.request_id == "request-123"
    assert error.status_code == 422
    assert error.details == {"field": "name"}


@pytest.mark.parametrize(
    ("status_code", "expected_type"),
    [
        (400, RequestError),
        (418, RequestError),
        (499, RequestError),
        (500, ServerError),
        (504, ServerError),
    ],
)
def test_unknown_codes_fall_back_based_on_http_status(
    status_code: int,
    expected_type: type[ControlTowerError],
) -> None:
    error = _exception_from_error(
        message="Unknown failure",
        code="FUTURE_ERROR",
        request_id=None,
        status_code=status_code,
        details=None,
    )

    assert type(error) is expected_type


def test_rate_limit_error_exposes_retry_after() -> None:
    error = _exception_from_error(
        message="Wait",
        code="RATE_LIMITED",
        request_id="request-rate",
        status_code=429,
        details={"retryAfter": 1.5},
        retry_after=3.0,
    )

    assert isinstance(error, RateLimitError)
    assert error.retry_after == 3.0


def test_exception_hierarchy_includes_client_side_terminal_failures() -> None:
    assert issubclass(ContentProcessingError, ControlTowerError)
    assert issubclass(PollingTimeoutError, ControlTowerError)


def test_exception_string_and_repr_redact_auth_and_upload_secrets() -> None:
    api_key = "aegis_sdk_extremely_secret"
    upload_token = "delegated-upload-secret"
    error = RequestError(
        f"Authorization: Bearer {api_key}; upload token {upload_token}",
        details={"uploadToken": upload_token, "apiKey": api_key},
        status_code=400,
    )

    rendered = f"{error!s} {error!r}"
    assert api_key not in rendered
    assert upload_token not in rendered
    assert "[REDACTED]" in rendered
