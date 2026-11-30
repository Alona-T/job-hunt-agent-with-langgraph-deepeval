"""Job sources used by the collector agent. Each returns normalized Job objects."""

from .adzuna import AdzunaSource
from .base import JobSource, SourceError
from .jsearch import JSearchSource
from .mock import MockSource

__all__ = ["AdzunaSource", "JSearchSource", "JobSource", "MockSource", "SourceError"]
