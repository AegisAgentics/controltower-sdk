"""Typed domain resource clients."""

from .collections import AsyncCollectionsResource, CollectionsResource
from .connectors import (
    AsyncCartaResource,
    AsyncDropboxResource,
    AsyncGmailResource,
    AsyncGoogleCalendarResource,
    AsyncGoogleDriveResource,
    AsyncGranolaResource,
    CartaResource,
    DropboxResource,
    GmailResource,
    GoogleCalendarResource,
    GoogleDriveResource,
    GranolaResource,
)
from .content import AsyncContentResource, ContentResource

__all__ = [
    "AsyncCollectionsResource",
    "AsyncContentResource",
    "AsyncCartaResource",
    "AsyncDropboxResource",
    "AsyncGmailResource",
    "AsyncGoogleCalendarResource",
    "AsyncGoogleDriveResource",
    "AsyncGranolaResource",
    "CartaResource",
    "CollectionsResource",
    "ContentResource",
    "DropboxResource",
    "GmailResource",
    "GoogleCalendarResource",
    "GoogleDriveResource",
    "GranolaResource",
]
