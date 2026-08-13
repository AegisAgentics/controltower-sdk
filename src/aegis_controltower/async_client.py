"""Public asynchronous ControlTower client."""

from __future__ import annotations

from types import TracebackType
from typing import Any

from ._config import ClientConfig, RetryPolicy
from ._transport import AsyncGraphQLTransport
from .client import TimeoutValue
from .exceptions import RequestError
from .resources.collections import AsyncCollectionsResource
from .resources.content import AsyncContentResource
from .resources.groups import AsyncGroupsResource
from .resources.members import AsyncMembersResource
from .resources.retrieval import AsyncRetrievalResource
from .resources.web import AsyncWebResource


class AsyncControlTower:
    """Asynchronous typed client for the Aegis ControlTower SDK API."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: TimeoutValue | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        """Initialize an authenticated asynchronous client.

        Args:
            api_key: SDK key, or `AEGIS_CONTROLTOWER_API_KEY` when omitted.
            base_url: API origin, or environment/default configuration when omitted.
            timeout: HTTP timeout seconds, phases, or HTTPX timeout object.
            retry_policy: Optional bounded transport retry policy.

        Raises:
            ConfigurationError: If client configuration is absent or invalid.
        """
        config_values: dict[str, Any] = {}
        if api_key is not None:
            config_values["api_key"] = api_key
        if base_url is not None:
            config_values["base_url"] = base_url
        if timeout is not None:
            config_values["timeout"] = timeout
        if retry_policy is not None:
            config_values["retry_policy"] = retry_policy
        self._transport = AsyncGraphQLTransport(ClientConfig(**config_values))
        self._closed = False
        self.collections = AsyncCollectionsResource(
            self._transport,
            _ensure_open=self._ensure_open,
        )
        self.content = AsyncContentResource(
            self._transport,
            _ensure_open=self._ensure_open,
        )
        self.retrieval = AsyncRetrievalResource(self._transport, _ensure_open=self._ensure_open)
        self.web = AsyncWebResource(self._transport, _ensure_open=self._ensure_open)
        self.members = AsyncMembersResource(self._transport, _ensure_open=self._ensure_open)
        self.groups = AsyncGroupsResource(self._transport, _ensure_open=self._ensure_open)

    async def __aenter__(self) -> AsyncControlTower:
        """Enter the asynchronous client context.

        Returns:
            This open client.

        Raises:
            RequestError: If the client was already closed.
        """
        self._ensure_open()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close HTTP resources when leaving the asynchronous client context.

        Args:
            exc_type: Exception type raised inside the context, if any.
            exc_value: Exception value raised inside the context, if any.
            traceback: Traceback raised inside the context, if any.
        """
        await self.aclose()

    async def aclose(self) -> None:
        """Close owned HTTP resources; repeated calls have no effect."""
        if self._closed:
            return
        self._closed = True
        await self._transport.aclose()

    def _ensure_open(self) -> None:
        if self._closed:
            raise RequestError("ControlTower client is closed")


__all__ = ["AsyncControlTower"]
