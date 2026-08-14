"""Safe, typed exceptions raised by the ControlTower SDK."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_REDACTED = "[REDACTED]"
_SENSITIVE_KEY_PARTS = ("authorization", "api_key", "apikey", "token", "secret")
_MESSAGE_PATTERNS = (
    re.compile(r"(?i)(authorization\s*:\s*bearer\s+)[^\s,;}]+"),
    re.compile(r"(?i)(bearer\s+)[^\s,;}]+"),
    re.compile(r"aegis_sdk_[A-Za-z0-9_-]+"),
    re.compile(r"agk_[A-Za-z0-9_-]+"),
    re.compile(r"(?i)(upload[ _-]?token\s*[=:]?\s*)[^\s,;}]+"),
)


def _redact_text(value: str) -> str:
    redacted = value
    for pattern in _MESSAGE_PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(rf"\1{_REDACTED}", redacted)
        else:
            redacted = pattern.sub(_REDACTED, redacted)
    return redacted


def _redact_value(value: Any, *, sensitive: bool = False) -> Any:
    if sensitive:
        return _REDACTED
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, Mapping):
        return {
            str(key): _redact_value(
                item,
                sensitive=any(part in str(key).lower() for part in _SENSITIVE_KEY_PARTS),
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    return value


class ControlTowerError(Exception):
    """Base exception for safe SDK failures.

    Attributes:
        code: Stable server error code, when supplied.
        request_id: Server or client request identifier, when available.
        status_code: HTTP response status, when available.
        details: Safe structured response details.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        request_id: str | None = None,
        status_code: int | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Initialize a redacted SDK exception.

        Args:
            message: Safe human-readable failure message.
            code: Stable server error code, when supplied.
            request_id: Server or client request identifier.
            status_code: HTTP response status.
            details: Structured server details. Sensitive fields are redacted.
        """
        safe_message = _redact_text(str(message))
        super().__init__(safe_message)
        self.message = safe_message
        self.code = _redact_text(code) if code is not None else None
        self.request_id = _redact_text(request_id) if request_id is not None else None
        self.status_code = status_code
        safe_details = _redact_value(details) if details is not None else None
        self.details = safe_details if isinstance(safe_details, dict) else None

    def __repr__(self) -> str:
        """Return a diagnostic representation containing only redacted values."""
        fields = (
            f"message={self.message!r}",
            f"code={self.code!r}",
            f"request_id={self.request_id!r}",
            f"status_code={self.status_code!r}",
            f"details={self.details!r}",
        )
        return f"{type(self).__name__}({', '.join(fields)})"


class ConfigurationError(ControlTowerError):
    """Raised when SDK configuration is absent or invalid."""


class RequestError(ControlTowerError):
    """Raised when a request cannot be sent or accepted."""


class ConfirmationRequiredError(RequestError):
    """Raised when a governed write awaits an existing audit confirmation."""

    def __init__(
        self,
        message: str,
        *,
        operation_id: str | None = None,
        confirmation_policy: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(message, **kwargs)
        self.operation_id = _redact_text(operation_id) if operation_id is not None else None
        self.confirmation_policy = (
            _redact_text(confirmation_policy) if confirmation_policy is not None else None
        )


class UnsupportedTransportError(RequestError):
    """Raised when the selected governed connector transport is unavailable."""


class AuthenticationError(ControlTowerError):
    """Raised when the SDK API key cannot authenticate."""


class PermissionDeniedError(ControlTowerError):
    """Raised when the authenticated principal lacks access."""


class NotFoundError(ControlTowerError):
    """Raised when a resource is absent or concealed."""


class ValidationError(ControlTowerError):
    """Raised when operation input violates the API contract."""


class RateLimitError(ControlTowerError):
    """Raised when the API rate limit is exhausted."""

    def __init__(self, message: str, *, retry_after: float | None = None, **kwargs: Any) -> None:
        """Initialize a rate-limit error.

        Args:
            message: Safe human-readable failure message.
            retry_after: Suggested delay in seconds, when supplied.
            **kwargs: Base exception metadata.
        """
        super().__init__(message, **kwargs)
        self.retry_after = retry_after

    def __repr__(self) -> str:
        """Return a diagnostic representation containing only redacted values."""
        return f"{super().__repr__()[:-1]}, retry_after={self.retry_after!r})"


class ServerError(ControlTowerError):
    """Raised when ControlTower or an intermediary fails."""


class ContentProcessingError(ControlTowerError):
    """Raised when asynchronous content processing ends in failure."""


class PollingTimeoutError(ControlTowerError):
    """Raised when a client-side content polling deadline expires."""


_ERROR_TYPES: dict[str, type[ControlTowerError]] = {
    "SDK_AUTHENTICATION_REQUIRED": AuthenticationError,
    "SDK_API_KEY_INVALID": AuthenticationError,
    "SDK_MEMBERSHIP_INACTIVE": PermissionDeniedError,
    "FORBIDDEN": PermissionDeniedError,
    "NOT_FOUND": NotFoundError,
    "VALIDATION_FAILED": ValidationError,
    "RATE_LIMITED": RateLimitError,
    "QUERY_LIMIT_EXCEEDED": RequestError,
    "GRAPHQL_VALIDATION_FAILED": RequestError,
    "INVALID_REQUEST": RequestError,
    "OPERATION_NOT_ALLOWED": RequestError,
    "INTROSPECTION_DISABLED": RequestError,
    "REQUEST_TOO_LARGE": RequestError,
    "UNSUPPORTED_MEDIA_TYPE": RequestError,
    "METHOD_NOT_ALLOWED": RequestError,
    "SERVICE_UNAVAILABLE": ServerError,
    "INTERNAL_SERVER_ERROR": ServerError,
    "RETRIEVAL_PROVIDER_NOT_CONFIGURED": ServerError,
    "RETRIEVAL_PROVIDER_MISMATCH": ServerError,
    "RETRIEVAL_PROVIDER_UNAVAILABLE": ServerError,
    "RETRIEVAL_PROJECTIONS_REQUIRED": ServerError,
    "VECTOR_RETRIEVAL_UNAVAILABLE": ServerError,
    "KEYWORD_RETRIEVAL_UNAVAILABLE": ServerError,
    "OBSERVABLE_RETRIEVAL_UNAVAILABLE": ServerError,
    "FACT_RETRIEVAL_UNAVAILABLE": ServerError,
}


def _exception_from_error(
    *,
    message: str,
    code: str | None,
    request_id: str | None,
    status_code: int,
    details: Mapping[str, Any] | None,
    retry_after: float | None = None,
) -> ControlTowerError:
    exception_type = _ERROR_TYPES.get(code or "")
    if exception_type is None:
        exception_type = ServerError if status_code >= 500 else RequestError
    kwargs: dict[str, Any] = {
        "code": code,
        "request_id": request_id,
        "status_code": status_code,
        "details": details,
    }
    if exception_type is RateLimitError:
        return RateLimitError(message, retry_after=retry_after, **kwargs)
    return exception_type(message, **kwargs)


__all__ = [
    "AuthenticationError",
    "ConfigurationError",
    "ContentProcessingError",
    "ControlTowerError",
    "NotFoundError",
    "PermissionDeniedError",
    "PollingTimeoutError",
    "RateLimitError",
    "RequestError",
    "ServerError",
    "UnsupportedTransportError",
    "ValidationError",
]
