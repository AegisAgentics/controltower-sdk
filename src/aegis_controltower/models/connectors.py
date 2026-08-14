"""Typed inputs and normalized outputs for governed connector capabilities."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from .common import NonEmptyStr, RequestModel, ResponseModel


class CalendarListEventsRequest(RequestModel):
    """Arguments for ``google_calendar.list_events``."""

    calendar_id: NonEmptyStr | None = Field(default=None, alias="calendarId")
    time_min: str | None = Field(default=None, alias="timeMin")
    time_max: str | None = Field(default=None, alias="timeMax")
    page_token: NonEmptyStr | None = Field(default=None, alias="pageToken")
    max_results: int | None = Field(default=None, alias="maxResults", ge=1, le=250)


class CalendarListCalendarsRequest(RequestModel):
    """Arguments for ``google_calendar.list_calendars``."""

    page_token: NonEmptyStr | None = Field(default=None, alias="pageToken")
    max_results: int | None = Field(default=None, alias="maxResults", ge=1, le=250)


class CalendarGetEventRequest(RequestModel):
    """Arguments for ``google_calendar.get_event``."""

    calendar_id: NonEmptyStr = Field(alias="calendarId")
    event_id: NonEmptyStr = Field(alias="eventId")


class CalendarPatchEventPrivatePropertiesRequest(RequestModel):
    """Arguments for a confirmation-gated Calendar private-property patch."""

    calendar_id: NonEmptyStr = Field(alias="calendarId")
    event_id: NonEmptyStr = Field(alias="eventId")
    private_properties: dict[str, str] = Field(alias="privateProperties", min_length=1)
    confirmation_summary: NonEmptyStr = Field(alias="confirmationSummary", max_length=2000)


class DropboxListFolderRequest(RequestModel):
    """Arguments for ``dropbox.list_folder``."""

    path: str | None = None
    cursor: NonEmptyStr | None = None
    limit: int | None = Field(default=None, ge=1, le=2000)


class DropboxGetFileContentRequest(RequestModel):
    """Arguments for ``dropbox.get_file_content``."""

    file_id: NonEmptyStr = Field(alias="fileId")
    revision: NonEmptyStr | None = None


class GranolaListNotesRequest(RequestModel):
    """Arguments for ``granola.list_notes``."""

    cursor: NonEmptyStr | None = None
    since: str | None = None
    limit: int | None = Field(default=None, ge=1, le=100)


class GranolaGetNoteRequest(RequestModel):
    """Arguments for ``granola.get_note``."""

    note_id: NonEmptyStr = Field(alias="noteId")


class CartaListInvestmentsRequest(RequestModel):
    """Arguments for ``carta.list_investments``."""

    page_token: NonEmptyStr | None = Field(default=None, alias="pageToken")
    page_size: int | None = Field(default=None, alias="pageSize", ge=1, le=50)


class GmailListEmailsRequest(RequestModel):
    """Arguments for ``gmail.list_emails``."""

    query: NonEmptyStr = Field(max_length=2048)
    label_ids: list[NonEmptyStr] | None = Field(default=None, alias="labelIds", max_length=25)
    max_results: int | None = Field(default=None, alias="maxResults", ge=1, le=25)
    page_token: NonEmptyStr | None = Field(default=None, alias="pageToken")
    include_spam_trash: bool | None = Field(default=None, alias="includeSpamTrash")


class DriveSearchFilesRequest(RequestModel):
    """Arguments for ``google_drive.search_files``."""

    query: NonEmptyStr = Field(max_length=2048)
    folder_id: NonEmptyStr | None = Field(default=None, alias="folderId")
    mime_types: list[NonEmptyStr] | None = Field(default=None, alias="mimeTypes", max_length=25)
    page_size: int | None = Field(default=None, alias="pageSize", ge=1, le=25)
    page_token: NonEmptyStr | None = Field(default=None, alias="pageToken")
    include_shared_drives: bool | None = Field(default=None, alias="includeSharedDrives")


class DriveExportFileRequest(RequestModel):
    """Arguments for ``google_drive.export_file``."""

    file_id: NonEmptyStr = Field(alias="fileId")
    mime_type: NonEmptyStr = Field(alias="mimeType", max_length=255)
    max_bytes: int | None = Field(default=None, alias="maxBytes", ge=1, le=10_485_760)


class DriveListFileLabelsRequest(RequestModel):
    """Arguments for ``google_drive.list_file_labels``."""

    file_id: NonEmptyStr = Field(alias="fileId")


class DriveUpdateFileLabelsRequest(RequestModel):
    """Arguments for ``google_drive.update_file_labels``."""

    file_id: NonEmptyStr = Field(alias="fileId")
    label_modifications: list[dict[str, Any]] = Field(
        alias="labelModifications", min_length=1, max_length=25
    )
    confirmation_summary: NonEmptyStr = Field(alias="confirmationSummary", max_length=2000)


class CalendarEventsPage(ResponseModel):
    """Normalized calendar page."""

    events: list[dict[str, Any]]
    next_page_token: str | None = Field(alias="nextPageToken")


class CalendarCalendarsPage(ResponseModel):
    """Normalized Calendar discovery page."""

    calendars: list[dict[str, Any]]
    next_page_token: str | None = Field(alias="nextPageToken")


class CalendarEvent(ResponseModel):
    """Sanitized detail for one scoped Calendar event."""

    event: dict[str, Any]

    @property
    def event_id(self) -> str:
        """Return the known event identifier from the sanitized detail.

        Returns:
            The canonical event identifier.
        """
        return str(self.event["eventId"])


class CalendarPrivatePropertiesPatch(ResponseModel):
    """Sanitized result of one private-property update."""

    status: str
    event: dict[str, Any]

    @property
    def event_id(self) -> str:
        """Return the known event identifier from the sanitized result."""
        return str(self.event["eventId"])


class DropboxFolderPage(ResponseModel):
    """Normalized Dropbox folder page."""

    entries: list[dict[str, Any]]
    cursor: str
    has_more: bool = Field(alias="hasMore")


class DropboxFileContent(ResponseModel):
    """Bounded Dropbox file content."""

    file_id: str = Field(alias="fileId")
    content: str
    truncated: bool
    mime_type: str | None = Field(alias="mimeType")


class GranolaNotesPage(ResponseModel):
    """Normalized Granola note page."""

    notes: list[dict[str, Any]]
    next_cursor: str | None = Field(alias="nextCursor")


class GranolaNote(ResponseModel):
    """One visible Granola note."""

    note: dict[str, Any]


class CartaInvestmentsPage(ResponseModel):
    """Normalized Carta investment page."""

    investments: list[dict[str, Any]]
    next_page_token: str | None = Field(alias="nextPageToken")


class ConnectorResult(ResponseModel):
    """Safe result for a fixed provider capability with evolving output fields."""

    data: dict[str, Any]


__all__ = [
    "CalendarEventsPage",
    "CalendarCalendarsPage",
    "CalendarEvent",
    "CalendarListCalendarsRequest",
    "CalendarGetEventRequest",
    "CalendarListEventsRequest",
    "CalendarPatchEventPrivatePropertiesRequest",
    "CalendarPrivatePropertiesPatch",
    "CartaInvestmentsPage",
    "CartaListInvestmentsRequest",
    "ConnectorResult",
    "DropboxFileContent",
    "DropboxFolderPage",
    "DropboxGetFileContentRequest",
    "DropboxListFolderRequest",
    "DriveSearchFilesRequest",
    "DriveExportFileRequest",
    "DriveListFileLabelsRequest",
    "DriveUpdateFileLabelsRequest",
    "GmailListEmailsRequest",
    "GranolaGetNoteRequest",
    "GranolaListNotesRequest",
    "GranolaNote",
    "GranolaNotesPage",
]
