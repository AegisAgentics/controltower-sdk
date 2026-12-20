"""Public synchronous ControlTower client."""

from __future__ import annotations

from typing import Any

import httpx

from ._config import ClientConfig, RetryPolicy
from ._connector_transport import ConnectorDispatcher, ConnectorTransportMode, _McpTransport
from ._transport import GraphQLTransport
from .exceptions import RequestError
from .resources.collections import CollectionsResource
from .resources.connectors import (
    CartaResource,
    DropboxResource,
    GmailResource,
    GoogleCalendarResource,
    GoogleDriveResource,
    GranolaResource,
)
from .resources.content import ContentResource
from .resources.groups import GroupsResource
from .resources.members import MembersResource
from .resources.retrieval import RetrievalResource
from .resources.web import WebResource

TimeoutValue = float | tuple[float, float, float, float] | httpx.Timeout


class ControlTower:
    """Synchronous typed client for the Aegis ControlTower SDK API."""

    def __init__(
        self,
        api_key: str | None = None,
        agent_api_key: str | None = None,
        base_url: str | None = None,
        gateway_url: str | None = None,
        connector_transport: ConnectorTransportMode | None = None,
        mcp_transport: _McpTransport | None = None,
        timeout: TimeoutValue | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        """Initialize an authenticated synchronous client.

        Args:
            api_key: SDK key, or `AEGIS_CONTROLTOWER_API_KEY` when omitted.
            agent_api_key: Agent key, or `AEGIS_CONTROLTOWER_AGENT_API_KEY` when omitted.
            base_url: API origin, or environment/default configuration when omitted.
            gateway_url: Connector gateway origin, or `AEGIS_CONTROLTOWER_GATEWAY_URL`.
            connector_transport: Connector route override, either `proxy` or configured `mcp`.
            mcp_transport: Explicit MCP adapter used only when the MCP route is selected.
            timeout: HTTP timeout seconds, phases, or HTTPX timeout object.
            retry_policy: Optional bounded transport retry policy.

        Raises:
            ConfigurationError: If client configuration is absent or invalid.
        """
        config_values: dict[str, Any] = {}
        if api_key is not None:
            config_values["api_key"] = api_key
        if agent_api_key is not None:
            config_values["agent_api_key"] = agent_api_key
        if base_url is not None:
            config_values["base_url"] = base_url
        if gateway_url is not None:
            config_values["gateway_url"] = gateway_url
        if connector_transport is not None:
            config_values["connector_transport"] = connector_transport
        if timeout is not None:
            config_values["timeout"] = timeout
        if retry_policy is not None:
            config_values["retry_policy"] = retry_policy
        config = ClientConfig(**config_values)
        self._transport = GraphQLTransport(config)
        self._connector_dispatcher = ConnectorDispatcher(config, mcp_transport=mcp_transport)
        self._closed = False
        self.collections = CollectionsResource(
            self._transport,
            _ensure_open=self._ensure_open,
        )
        self.content = ContentResource(
            self._transport,
            _original_dispatcher=self._connector_dispatcher,
            _ensure_open=self._ensure_open,
        )
        self.retrieval = RetrievalResource(self._transport, _ensure_open=self._ensure_open)
        self.web = WebResource(self._transport, _ensure_open=self._ensure_open)
        self.members = MembersResource(self._transport, _ensure_open=self._ensure_open)
        self.groups = GroupsResource(self._transport, _ensure_open=self._ensure_open)
        self.gmail = GmailResource(self._connector_dispatcher, _ensure_open=self._ensure_open)
        self.google_drive = GoogleDriveResource(
            self._connector_dispatcher, _ensure_open=self._ensure_open
        )
        self.google_calendar = GoogleCalendarResource(
            self._connector_dispatcher, _ensure_open=self._ensure_open
        )
        self.dropbox = DropboxResource(self._connector_dispatcher, _ensure_open=self._ensure_open)
        self.granola = GranolaResource(self._connector_dispatcher, _ensure_open=self._ensure_open)
        self.carta = CartaResource(self._connector_dispatcher, _ensure_open=self._ensure_open)

    def __enter__(self) -> ControlTower:
        """Enter the synchronous client context.

        Returns:
            This open client.

        Raises:
            RequestError: If the client was already closed.
        """
        self._ensure_open()
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        """Close HTTP resources when leaving the client context.

        Args:
            exc_type: Exception type raised inside the context, if any.
            exc_value: Exception value raised inside the context, if any.
            traceback: Traceback raised inside the context, if any.
        """
        self.close()

    def close(self) -> None:
        """Close owned HTTP resources; repeated calls have no effect."""
        if self._closed:
            return
        self._closed = True
        self._transport.close()
        self._connector_dispatcher.close()

    def _ensure_open(self) -> None:
        if self._closed:
            raise RequestError("ControlTower client is closed")


__all__ = ["ControlTower"]
