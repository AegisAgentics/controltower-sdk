"""Validated immutable SDK configuration."""

from __future__ import annotations

import math
import os
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
)
from pydantic import (
    ValidationError as PydanticValidationError,
)

from .exceptions import ConfigurationError

_DEFAULT_BASE_URL = "https://api.3.aegisagentics.com"
_DEFAULT_GATEWAY_URL = "https://mcp.3.aegisagentics.com"
_GRAPHQL_PATH = "/v1/sdk/graphql"
_CONNECTOR_TRANSPORTS = frozenset({"proxy", "mcp"})


class RetryPolicy(BaseModel):
    """Bounded retry policy for transport-level transient failures."""

    model_config = ConfigDict(frozen=True)

    total_attempts: int = Field(default=3, ge=1)
    initial_backoff: float = Field(default=0.5, gt=0)
    max_backoff: float = Field(default=4.0, gt=0)

    @field_validator("initial_backoff", "max_backoff")
    @classmethod
    def _finite_delay(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("retry delays must be finite")
        return value

    def delay_for_retry(self, retry_number: int, retry_after: float | None = None) -> float:
        """Calculate the delay before a numbered retry.

        Args:
            retry_number: One-based retry number after the initial attempt.
            retry_after: Optional server-specified minimum delay in seconds.

        Returns:
            The bounded exponential delay, raised to a server minimum when supplied.

        Raises:
            ValueError: If either argument is invalid.
        """
        if retry_number < 1:
            raise ValueError("retry_number must be at least one")
        delay = min(self.initial_backoff * (2 ** (retry_number - 1)), self.max_backoff)
        if retry_after is None:
            return float(delay)
        if not math.isfinite(retry_after) or retry_after < 0:
            raise ValueError("retry_after must be finite and non-negative")
        return float(max(delay, retry_after))


class ClientConfig(BaseModel):
    """Immutable validated settings for ControlTower transports.

    Constructor arguments take precedence over `AEGIS_CONTROLTOWER_API_KEY` and
    `AEGIS_CONTROLTOWER_BASE_URL` environment variables.
    """

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    api_key: SecretStr | None = None
    agent_api_key: SecretStr | None = None
    base_url: str = _DEFAULT_BASE_URL
    gateway_url: str = _DEFAULT_GATEWAY_URL
    connector_transport: Literal["proxy", "mcp"] = "proxy"
    timeout: tuple[float, float, float, float] = (10.0, 60.0, 60.0, 60.0)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)

    def __init__(self, **data: Any) -> None:
        """Build validated settings from explicit values and the environment.

        Args:
            **data: Explicit configuration values.

        Raises:
            ConfigurationError: If a required or supplied value is invalid.
        """
        values = dict(data)
        if "api_key" not in values:
            values["api_key"] = os.environ.get("AEGIS_CONTROLTOWER_API_KEY")
        if "agent_api_key" not in values:
            values["agent_api_key"] = os.environ.get("AEGIS_CONTROLTOWER_AGENT_API_KEY")
        custom_base = "base_url" in values or "AEGIS_CONTROLTOWER_BASE_URL" in os.environ
        if "base_url" not in values:
            values["base_url"] = os.environ.get("AEGIS_CONTROLTOWER_BASE_URL", _DEFAULT_BASE_URL)
        if "gateway_url" not in values:
            values["gateway_url"] = os.environ.get(
                "AEGIS_CONTROLTOWER_GATEWAY_URL",
                values["base_url"] if custom_base else _DEFAULT_GATEWAY_URL,
            )
        if "connector_transport" not in values:
            values["connector_transport"] = os.environ.get("AEGIS_CONNECTOR_TRANSPORT", "proxy")
        try:
            super().__init__(**values)
        except PydanticValidationError as exc:
            messages = " ".join(str(error.get("msg", "")) for error in exc.errors())
            if "connector transport" in messages.lower():
                message = "ControlTower connector transport must be proxy or mcp"
            elif "aegis_sdk_" in messages:
                message = "ControlTower API key must begin with aegis_sdk_"
            elif "agk_" in messages:
                message = "ControlTower agent API key must begin with agk_"
            elif "timeout" in messages.lower():
                message = "ControlTower timeout phases must be finite and positive"
            else:
                message = "ControlTower client configuration is invalid"
            raise ConfigurationError(message) from None
        if self.api_key is None and self.agent_api_key is None:
            raise ConfigurationError("ControlTower API key or agent API key is required")

    @field_validator("api_key", mode="before")
    @classmethod
    def _validate_api_key(cls, value: Any) -> Any:
        if isinstance(value, SecretStr):
            raw_value = value.get_secret_value()
        else:
            raw_value = value
        if raw_value is None:
            return None
        if not isinstance(raw_value, str) or not raw_value.startswith("aegis_sdk_"):
            raise ValueError("API key must begin with aegis_sdk_")
        return value

    @field_validator("agent_api_key", mode="before")
    @classmethod
    def _validate_agent_api_key(cls, value: Any) -> Any:
        if isinstance(value, SecretStr):
            raw_value = value.get_secret_value()
        else:
            raw_value = value
        if raw_value is None:
            return None
        if not isinstance(raw_value, str) or not raw_value.startswith("agk_"):
            raise ValueError("agent API key must begin with agk_")
        return value

    @field_validator("base_url", mode="before")
    @classmethod
    def _normalize_base_url(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("base URL must be a string")
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("base URL must be an absolute HTTP(S) URL")
        return normalized

    @field_validator("gateway_url", mode="before")
    @classmethod
    def _normalize_gateway_url(cls, value: Any) -> str:
        return cls._normalize_base_url(value)

    @field_validator("connector_transport", mode="before")
    @classmethod
    def _validate_connector_transport(cls, value: Any) -> str:
        if not isinstance(value, str) or value not in _CONNECTOR_TRANSPORTS:
            raise ValueError("connector transport must be proxy or mcp")
        return value

    @field_validator("timeout", mode="before")
    @classmethod
    def _validate_timeout(cls, value: Any) -> tuple[float, float, float, float]:
        if isinstance(value, int | float):
            timeout = httpx.Timeout(float(value))
            phases = (timeout.connect, timeout.read, timeout.write, timeout.pool)
        elif isinstance(value, httpx.Timeout):
            phases = (value.connect, value.read, value.write, value.pool)
        elif isinstance(value, tuple | list) and len(value) == 4:
            phases = tuple(value)
        else:
            raise ValueError("timeout must be seconds, an httpx.Timeout, or four phase values")
        normalized: list[float] = []
        for phase in phases:
            if isinstance(phase, bool) or not isinstance(phase, int | float):
                raise ValueError("timeout phases must be finite and positive")
            normalized_phase = float(phase)
            if not math.isfinite(normalized_phase) or normalized_phase <= 0:
                raise ValueError("timeout phases must be finite and positive")
            normalized.append(normalized_phase)
        connect, read, write, pool = normalized
        return float(connect), float(read), float(write), float(pool)

    @property
    def httpx_timeout(self) -> httpx.Timeout:
        """Build a fresh mutable HTTPX timeout from immutable configuration phases.

        Returns:
            A new HTTPX timeout with this configuration's phase values.
        """
        connect, read, write, pool = self.timeout
        return httpx.Timeout(connect=connect, read=read, write=write, pool=pool)

    @property
    def endpoint(self) -> str:
        """Return the normalized public v1 GraphQL endpoint.

        Returns:
            The fully-qualified SDK GraphQL endpoint URL.
        """
        return f"{self.base_url}{_GRAPHQL_PATH}"

    @property
    def connector_gateway_endpoint(self) -> str:
        """Return the normalized governed connector gateway origin.

        Returns:
            The absolute connector-gateway origin without a trailing slash.
        """
        return self.gateway_url


__all__ = ["ClientConfig", "RetryPolicy"]
