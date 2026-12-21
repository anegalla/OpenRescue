from __future__ import annotations

from dataclasses import dataclass


class ScanCancelled(Exception):
    """Raised when a user cancels a scan."""


@dataclass(frozen=True)
class ScanResult:
    path: str
    name: str
    extension: str
    size: int
    mode: str
    confidence: str | None = None
    sha256: str | None = None
    offset: int | None = None
