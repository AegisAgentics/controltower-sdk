"""Typed resources for governed provider capabilities."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, cast

from pydantic import BaseModel

from .._connector_transport import (
    AsyncConnectorDispatcher,
    ConnectorDispatcher,
    ConnectorTransportMode,
)
from .._types import JsonValue
from ..models.connectors import (
    CalendarCalendarsPage,
    CalendarEvent,
    CalendarEventsPage,
    CalendarGetEventRequest,
    CalendarListCalendarsRequest,
    CalendarListEventsRequest,
    CalendarPatchEventPrivatePropertiesRequest,
    CalendarPrivatePropertiesPatch,
    CartaInvestmentsPage,
    CartaListInvestmentsRequest,
    ConnectorResult,
    DriveExportFileRequest,
    DriveListFileLabelsRequest,
    DriveSearchFilesRequest,
    DriveUpdateFileLabelsRequest,
    DropboxFileContent,
    DropboxFolderPage,
    DropboxGetFileContentRequest,
    DropboxListFolderRequest,
    GmailListEmailsRequest,
    GranolaGetNoteRequest,
    GranolaListNotesRequest,
    GranolaNote,
    GranolaNotesPage,
)


def _open() -> None:
    return None


def _arguments(model: BaseModel) -> dict[str, JsonValue]:
    return cast(
        dict[str, JsonValue], model.model_dump(by_alias=True, exclude_none=True, mode="json")
    )


class _SyncConnectorResource:
    def __init__(
        self,
        dispatcher: ConnectorDispatcher,
        *,
        transport: ConnectorTransportMode | None = None,
        _ensure_open: Callable[[], None] = _open,
    ) -> None:
        self._dispatcher = dispatcher
        self._transport = transport
        self._ensure_open = _ensure_open

    def _call(
        self,
        capability_id: str,
        connector_id: str,
        arguments: Mapping[str, JsonValue],
        *,
        transport: ConnectorTransportMode | None,
        idempotency_key: str | None,
        aegis_correlation: Mapping[str, JsonValue] | None,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_open()
        return self._dispatcher.execute(
            capability_id,
            connector_id,
            arguments,
            transport=transport or self._transport,
            idempotency_key=idempotency_key,
            aegis_correlation=aegis_correlation,
            confirmation_token=confirmation_token,
        )


class _AsyncConnectorResource:
    def __init__(
        self,
        dispatcher: AsyncConnectorDispatcher,
        *,
        transport: ConnectorTransportMode | None = None,
        _ensure_open: Callable[[], None] = _open,
    ) -> None:
        self._dispatcher = dispatcher
        self._transport = transport
        self._ensure_open = _ensure_open

    async def _call(
        self,
        capability_id: str,
        connector_id: str,
        arguments: Mapping[str, JsonValue],
        *,
        transport: ConnectorTransportMode | None,
        idempotency_key: str | None,
        aegis_correlation: Mapping[str, JsonValue] | None,
        confirmation_token: str | None = None,
    ) -> dict[str, Any]:
        self._ensure_open()
        return await self._dispatcher.execute(
            capability_id,
            connector_id,
            arguments,
            transport=transport or self._transport,
            idempotency_key=idempotency_key,
            aegis_correlation=aegis_correlation,
            confirmation_token=confirmation_token,
        )


class GmailResource(_SyncConnectorResource):
    """Typed Gmail operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> GmailResource:
        """Return this typed resource pinned to one connector transport."""
        return GmailResource(self._dispatcher, transport=transport, _ensure_open=self._ensure_open)

    def list_emails(
        self,
        connector_id: str,
        query: str,
        *,
        label_ids: list[str] | None = None,
        max_results: int | None = None,
        page_token: str | None = None,
        include_spam_trash: bool | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """List Gmail messages through the fixed governed capability."""
        request = GmailListEmailsRequest(
            query=query,
            labelIds=label_ids,
            maxResults=max_results,
            pageToken=page_token,
            includeSpamTrash=include_spam_trash,
        )
        return ConnectorResult(
            data=self._call(
                "gmail.list_emails",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def get_email(
        self,
        connector_id: str,
        message_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Get one Gmail message through the fixed governed capability."""
        return ConnectorResult(
            data=self._call(
                "gmail.get_email",
                connector_id,
                {"messageId": message_id},
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def list_labels(
        self,
        connector_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """List Gmail labels through the fixed governed capability."""
        return ConnectorResult(
            data=self._call(
                "gmail.list_labels",
                connector_id,
                {},
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def create_label(
        self,
        connector_id: str,
        name: str,
        *,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Create one Gmail label through the fixed governed capability."""
        return ConnectorResult(
            data=self._call(
                "gmail.create_label",
                connector_id,
                {"name": name},
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
            )
        )

    def modify_email_labels(
        self,
        connector_id: str,
        message_id: str,
        *,
        add_label_ids: list[str] | None = None,
        remove_label_ids: list[str] | None = None,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Change Gmail labels through the fixed governed capability."""
        arguments: dict[str, JsonValue] = {"messageId": message_id}
        if add_label_ids is not None:
            arguments["addLabelIds"] = cast(list[JsonValue], add_label_ids)
        if remove_label_ids is not None:
            arguments["removeLabelIds"] = cast(list[JsonValue], remove_label_ids)
        return ConnectorResult(
            data=self._call(
                "gmail.modify_email_labels",
                connector_id,
                arguments,
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
                confirmation_token=confirmation_token,
            )
        )


class AsyncGmailResource(_AsyncConnectorResource):
    """Async typed Gmail operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> AsyncGmailResource:
        """Return this typed resource pinned to one connector transport."""
        return AsyncGmailResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    async def list_emails(
        self,
        connector_id: str,
        query: str,
        *,
        label_ids: list[str] | None = None,
        max_results: int | None = None,
        page_token: str | None = None,
        include_spam_trash: bool | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """List Gmail messages through the fixed governed capability."""
        request = GmailListEmailsRequest(
            query=query,
            labelIds=label_ids,
            maxResults=max_results,
            pageToken=page_token,
            includeSpamTrash=include_spam_trash,
        )
        return ConnectorResult(
            data=await self._call(
                "gmail.list_emails",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def get_email(
        self,
        connector_id: str,
        message_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Get one Gmail message through the fixed governed capability."""
        return ConnectorResult(
            data=await self._call(
                "gmail.get_email",
                connector_id,
                {"messageId": message_id},
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def list_labels(
        self,
        connector_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """List Gmail labels through the fixed governed capability."""
        return ConnectorResult(
            data=await self._call(
                "gmail.list_labels",
                connector_id,
                {},
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def create_label(
        self,
        connector_id: str,
        name: str,
        *,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Create one Gmail label through the fixed governed capability."""
        return ConnectorResult(
            data=await self._call(
                "gmail.create_label",
                connector_id,
                {"name": name},
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
            )
        )

    async def modify_email_labels(
        self,
        connector_id: str,
        message_id: str,
        *,
        add_label_ids: list[str] | None = None,
        remove_label_ids: list[str] | None = None,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Change Gmail labels through the fixed governed capability."""
        arguments: dict[str, JsonValue] = {"messageId": message_id}
        if add_label_ids is not None:
            arguments["addLabelIds"] = cast(list[JsonValue], add_label_ids)
        if remove_label_ids is not None:
            arguments["removeLabelIds"] = cast(list[JsonValue], remove_label_ids)
        return ConnectorResult(
            data=await self._call(
                "gmail.modify_email_labels",
                connector_id,
                arguments,
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
                confirmation_token=confirmation_token,
            )
        )


class GoogleDriveResource(_SyncConnectorResource):
    """Typed Google Drive operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> GoogleDriveResource:
        """Return this typed resource pinned to one connector transport."""
        return GoogleDriveResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    def search_files(
        self,
        connector_id: str,
        query: str,
        *,
        folder_id: str | None = None,
        mime_types: list[str] | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
        include_shared_drives: bool | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Search Google Drive through the fixed governed capability."""
        request = DriveSearchFilesRequest(
            query=query,
            folderId=folder_id,
            mimeTypes=mime_types,
            pageSize=page_size,
            pageToken=page_token,
            includeSharedDrives=include_shared_drives,
        )
        return ConnectorResult(
            data=self._call(
                "google_drive.search_files",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def get_file_content(
        self,
        connector_id: str,
        file_id: str,
        *,
        max_bytes: int | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Get bounded Google Drive content through the governed capability."""
        arguments: dict[str, JsonValue] = {"fileId": file_id}
        if max_bytes is not None:
            arguments["maxBytes"] = max_bytes
        return ConnectorResult(
            data=self._call(
                "google_drive.get_file_content",
                connector_id,
                arguments,
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def export_file(
        self,
        connector_id: str,
        file_id: str,
        mime_type: str,
        *,
        max_bytes: int | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Export a known Workspace file through the fixed governed capability."""
        request = DriveExportFileRequest(
            fileId=file_id, mimeType=mime_type, maxBytes=max_bytes
        )
        return ConnectorResult(
            data=self._call(
                "google_drive.export_file",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def list_file_labels(
        self,
        connector_id: str,
        file_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """List labels on a known Drive file through the governed capability."""
        request = DriveListFileLabelsRequest(fileId=file_id)
        return ConnectorResult(
            data=self._call(
                "google_drive.list_file_labels",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    def update_file_labels(
        self,
        connector_id: str,
        file_id: str,
        label_modifications: list[dict[str, Any]],
        *,
        confirmation_summary: str,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Update known Drive labels through the confirmation-gated capability."""
        request = DriveUpdateFileLabelsRequest(
            fileId=file_id,
            labelModifications=label_modifications,
            confirmationSummary=confirmation_summary,
        )
        return ConnectorResult(
            data=self._call(
                "google_drive.update_file_labels",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
                confirmation_token=confirmation_token,
            )
        )

    def ensure_fmbot_taxonomy_label(
        self,
        connector_id: str,
        *,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Ensure only FMbot's fixed taxonomy through the confirmation-gated path."""
        return ConnectorResult(
            data=self._call(
                "google_drive.ensure_fmbot_taxonomy_label",
                connector_id,
                {},
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
                confirmation_token=confirmation_token,
            )
        )

    def get_fmbot_taxonomy_label_status(
        self,
        connector_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Get status for only FMbot's fixed Drive taxonomy."""
        return ConnectorResult(
            data=self._call(
                "google_drive.get_fmbot_taxonomy_label_status",
                connector_id,
                {},
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )


class AsyncGoogleDriveResource(_AsyncConnectorResource):
    """Async typed Google Drive operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> AsyncGoogleDriveResource:
        """Return this typed resource pinned to one connector transport."""
        return AsyncGoogleDriveResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    async def search_files(
        self,
        connector_id: str,
        query: str,
        *,
        folder_id: str | None = None,
        mime_types: list[str] | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
        include_shared_drives: bool | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Search Google Drive through the fixed governed capability."""
        request = DriveSearchFilesRequest(
            query=query,
            folderId=folder_id,
            mimeTypes=mime_types,
            pageSize=page_size,
            pageToken=page_token,
            includeSharedDrives=include_shared_drives,
        )
        return ConnectorResult(
            data=await self._call(
                "google_drive.search_files",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def get_file_content(
        self,
        connector_id: str,
        file_id: str,
        *,
        max_bytes: int | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Get bounded Google Drive content through the governed capability."""
        arguments: dict[str, JsonValue] = {"fileId": file_id}
        if max_bytes is not None:
            arguments["maxBytes"] = max_bytes
        return ConnectorResult(
            data=await self._call(
                "google_drive.get_file_content",
                connector_id,
                arguments,
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def export_file(
        self,
        connector_id: str,
        file_id: str,
        mime_type: str,
        *,
        max_bytes: int | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Export a known Workspace file through the fixed governed capability."""
        request = DriveExportFileRequest(
            fileId=file_id, mimeType=mime_type, maxBytes=max_bytes
        )
        return ConnectorResult(
            data=await self._call(
                "google_drive.export_file",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def list_file_labels(
        self,
        connector_id: str,
        file_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """List labels on a known Drive file through the governed capability."""
        request = DriveListFileLabelsRequest(fileId=file_id)
        return ConnectorResult(
            data=await self._call(
                "google_drive.list_file_labels",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )

    async def update_file_labels(
        self,
        connector_id: str,
        file_id: str,
        label_modifications: list[dict[str, Any]],
        *,
        confirmation_summary: str,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Update known Drive labels through the confirmation-gated capability."""
        request = DriveUpdateFileLabelsRequest(
            fileId=file_id,
            labelModifications=label_modifications,
            confirmationSummary=confirmation_summary,
        )
        return ConnectorResult(
            data=await self._call(
                "google_drive.update_file_labels",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
                confirmation_token=confirmation_token,
            )
        )

    async def ensure_fmbot_taxonomy_label(
        self,
        connector_id: str,
        *,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Ensure only FMbot's fixed taxonomy through the confirmation-gated path."""
        return ConnectorResult(
            data=await self._call(
                "google_drive.ensure_fmbot_taxonomy_label",
                connector_id,
                {},
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=None,
                confirmation_token=confirmation_token,
            )
        )

    async def get_fmbot_taxonomy_label_status(
        self,
        connector_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
    ) -> ConnectorResult:
        """Get status for only FMbot's fixed Drive taxonomy."""
        return ConnectorResult(
            data=await self._call(
                "google_drive.get_fmbot_taxonomy_label_status",
                connector_id,
                {},
                transport=transport,
                idempotency_key=None,
                aegis_correlation=None,
            )
        )


class GoogleCalendarResource(_SyncConnectorResource):
    """Typed Google Calendar operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> GoogleCalendarResource:
        """Return this typed resource pinned to one connector transport."""
        return GoogleCalendarResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    def list_events(
        self,
        connector_id: str,
        *,
        calendar_id: str | None = None,
        time_min: str | None = None,
        time_max: str | None = None,
        page_token: str | None = None,
        max_results: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarEventsPage:
        """List calendar events through the fixed governed capability."""
        request = CalendarListEventsRequest(
            calendarId=calendar_id,
            timeMin=time_min,
            timeMax=time_max,
            pageToken=page_token,
            maxResults=max_results,
        )
        return CalendarEventsPage.model_validate(
            self._call(
                "google_calendar.list_events",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    def get_event(
        self,
        connector_id: str,
        calendar_id: str,
        event_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarEvent:
        """Get one scoped Calendar event through the fixed governed capability."""
        request = CalendarGetEventRequest(calendarId=calendar_id, eventId=event_id)
        return CalendarEvent.model_validate(
            self._call(
                "google_calendar.get_event",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    def list_calendars(
        self,
        connector_id: str,
        *,
        page_token: str | None = None,
        max_results: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarCalendarsPage:
        """List scoped calendars through the fixed governed capability."""
        request = CalendarListCalendarsRequest(
            pageToken=page_token, maxResults=max_results
        )
        return CalendarCalendarsPage.model_validate(
            self._call(
                "google_calendar.list_calendars",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    def patch_event_private_properties(
        self,
        connector_id: str,
        calendar_id: str,
        event_id: str,
        private_properties: dict[str, str],
        *,
        confirmation_summary: str,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarPrivatePropertiesPatch:
        """Update bounded event private properties through the governed write path."""
        request = CalendarPatchEventPrivatePropertiesRequest(
            calendarId=calendar_id,
            eventId=event_id,
            privateProperties=private_properties,
            confirmationSummary=confirmation_summary,
        )
        return CalendarPrivatePropertiesPatch.model_validate(
            self._call(
                "google_calendar.patch_event_private_properties",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=aegis_correlation,
                confirmation_token=confirmation_token,
            )
        )


class AsyncGoogleCalendarResource(_AsyncConnectorResource):
    """Async typed Google Calendar operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> AsyncGoogleCalendarResource:
        """Return this typed resource pinned to one connector transport."""
        return AsyncGoogleCalendarResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    async def list_events(
        self,
        connector_id: str,
        *,
        calendar_id: str | None = None,
        time_min: str | None = None,
        time_max: str | None = None,
        page_token: str | None = None,
        max_results: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarEventsPage:
        """List calendar events through the fixed governed capability."""
        request = CalendarListEventsRequest(
            calendarId=calendar_id,
            timeMin=time_min,
            timeMax=time_max,
            pageToken=page_token,
            maxResults=max_results,
        )
        return CalendarEventsPage.model_validate(
            await self._call(
                "google_calendar.list_events",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    async def get_event(
        self,
        connector_id: str,
        calendar_id: str,
        event_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarEvent:
        """Get one scoped Calendar event through the fixed governed capability."""
        request = CalendarGetEventRequest(calendarId=calendar_id, eventId=event_id)
        return CalendarEvent.model_validate(
            await self._call(
                "google_calendar.get_event",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    async def list_calendars(
        self,
        connector_id: str,
        *,
        page_token: str | None = None,
        max_results: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarCalendarsPage:
        """List scoped calendars through the fixed governed capability."""
        request = CalendarListCalendarsRequest(
            pageToken=page_token, maxResults=max_results
        )
        return CalendarCalendarsPage.model_validate(
            await self._call(
                "google_calendar.list_calendars",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    async def patch_event_private_properties(
        self,
        connector_id: str,
        calendar_id: str,
        event_id: str,
        private_properties: dict[str, str],
        *,
        confirmation_summary: str,
        confirmation_token: str | None = None,
        idempotency_key: str | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CalendarPrivatePropertiesPatch:
        """Update bounded event private properties through the governed write path."""
        request = CalendarPatchEventPrivatePropertiesRequest(
            calendarId=calendar_id,
            eventId=event_id,
            privateProperties=private_properties,
            confirmationSummary=confirmation_summary,
        )
        return CalendarPrivatePropertiesPatch.model_validate(
            await self._call(
                "google_calendar.patch_event_private_properties",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=idempotency_key,
                aegis_correlation=aegis_correlation,
                confirmation_token=confirmation_token,
            )
        )


class DropboxResource(_SyncConnectorResource):
    """Typed Dropbox operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> DropboxResource:
        """Return this typed resource pinned to one connector transport."""
        return DropboxResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    def list_folder(
        self,
        connector_id: str,
        *,
        path: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> DropboxFolderPage:
        """List a Dropbox folder through the fixed governed capability."""
        request = DropboxListFolderRequest(path=path, cursor=cursor, limit=limit)
        return DropboxFolderPage.model_validate(
            self._call(
                "dropbox.list_folder",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    def get_file_content(
        self,
        connector_id: str,
        file_id: str,
        *,
        revision: str | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> DropboxFileContent:
        """Get bounded Dropbox content through the fixed governed capability."""
        request = DropboxGetFileContentRequest(fileId=file_id, revision=revision)
        return DropboxFileContent.model_validate(
            self._call(
                "dropbox.get_file_content",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )


class AsyncDropboxResource(_AsyncConnectorResource):
    """Async typed Dropbox operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> AsyncDropboxResource:
        """Return this typed resource pinned to one connector transport."""
        return AsyncDropboxResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    async def list_folder(
        self,
        connector_id: str,
        *,
        path: str | None = None,
        cursor: str | None = None,
        limit: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> DropboxFolderPage:
        """List a Dropbox folder through the fixed governed capability."""
        request = DropboxListFolderRequest(path=path, cursor=cursor, limit=limit)
        return DropboxFolderPage.model_validate(
            await self._call(
                "dropbox.list_folder",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    async def get_file_content(
        self,
        connector_id: str,
        file_id: str,
        *,
        revision: str | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> DropboxFileContent:
        """Get bounded Dropbox content through the fixed governed capability."""
        request = DropboxGetFileContentRequest(fileId=file_id, revision=revision)
        return DropboxFileContent.model_validate(
            await self._call(
                "dropbox.get_file_content",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )


class GranolaResource(_SyncConnectorResource):
    """Typed Granola operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> GranolaResource:
        """Return this typed resource pinned to one connector transport."""
        return GranolaResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    def list_notes(
        self,
        connector_id: str,
        *,
        cursor: str | None = None,
        since: str | None = None,
        limit: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> GranolaNotesPage:
        """List Granola notes through the fixed governed capability."""
        request = GranolaListNotesRequest(cursor=cursor, since=since, limit=limit)
        return GranolaNotesPage.model_validate(
            self._call(
                "granola.list_notes",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    def get_note(
        self,
        connector_id: str,
        note_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> GranolaNote:
        """Get a Granola note through the fixed governed capability."""
        request = GranolaGetNoteRequest(noteId=note_id)
        return GranolaNote.model_validate(
            self._call(
                "granola.get_note",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )


class AsyncGranolaResource(_AsyncConnectorResource):
    """Async typed Granola operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> AsyncGranolaResource:
        """Return this typed resource pinned to one connector transport."""
        return AsyncGranolaResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    async def list_notes(
        self,
        connector_id: str,
        *,
        cursor: str | None = None,
        since: str | None = None,
        limit: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> GranolaNotesPage:
        """List Granola notes through the fixed governed capability."""
        request = GranolaListNotesRequest(cursor=cursor, since=since, limit=limit)
        return GranolaNotesPage.model_validate(
            await self._call(
                "granola.list_notes",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )

    async def get_note(
        self,
        connector_id: str,
        note_id: str,
        *,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> GranolaNote:
        """Get a Granola note through the fixed governed capability."""
        request = GranolaGetNoteRequest(noteId=note_id)
        return GranolaNote.model_validate(
            await self._call(
                "granola.get_note",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )


class CartaResource(_SyncConnectorResource):
    """Typed Carta operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> CartaResource:
        """Return this typed resource pinned to one connector transport."""
        return CartaResource(self._dispatcher, transport=transport, _ensure_open=self._ensure_open)

    def list_investments(
        self,
        connector_id: str,
        *,
        page_token: str | None = None,
        page_size: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CartaInvestmentsPage:
        """List Carta investments through the fixed governed capability."""
        request = CartaListInvestmentsRequest(pageToken=page_token, pageSize=page_size)
        return CartaInvestmentsPage.model_validate(
            self._call(
                "carta.list_investments",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )


class AsyncCartaResource(_AsyncConnectorResource):
    """Async typed Carta operations through the governed connector boundary."""

    def with_transport(self, transport: ConnectorTransportMode) -> AsyncCartaResource:
        """Return this typed resource pinned to one connector transport."""
        return AsyncCartaResource(
            self._dispatcher, transport=transport, _ensure_open=self._ensure_open
        )

    async def list_investments(
        self,
        connector_id: str,
        *,
        page_token: str | None = None,
        page_size: int | None = None,
        transport: ConnectorTransportMode | None = None,
        aegis_correlation: Mapping[str, JsonValue] | None = None,
    ) -> CartaInvestmentsPage:
        """List Carta investments through the fixed governed capability."""
        request = CartaListInvestmentsRequest(pageToken=page_token, pageSize=page_size)
        return CartaInvestmentsPage.model_validate(
            await self._call(
                "carta.list_investments",
                connector_id,
                _arguments(request),
                transport=transport,
                idempotency_key=None,
                aegis_correlation=aegis_correlation,
            )
        )


__all__ = [
    "AsyncCartaResource",
    "AsyncDropboxResource",
    "AsyncGmailResource",
    "AsyncGoogleCalendarResource",
    "AsyncGoogleDriveResource",
    "AsyncGranolaResource",
    "CartaResource",
    "DropboxResource",
    "GmailResource",
    "GoogleCalendarResource",
    "GoogleDriveResource",
    "GranolaResource",
]
