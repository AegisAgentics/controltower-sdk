"""Typed domain resource clients."""

from .collections import AsyncCollectionsResource, CollectionsResource
from .content import AsyncContentResource, ContentResource

__all__ = [
    "AsyncCollectionsResource",
    "AsyncContentResource",
    "CollectionsResource",
    "ContentResource",
]
