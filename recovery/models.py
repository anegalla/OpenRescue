from __future__ import annotations

from dataclasses import dataclass


class ScanCancelled(Exception):
    """Raised when a user cancels a scan."""


@dataclass(frozen=True)
class ScanResult:
    path: str | None
    name: str
    extension: str
    size: int
    mode: str
    source_path: str | None = None
    confidence: str | None = None
    sha256: str | None = None
    offset: int | None = None
    result_id: int | None = None
    selected: bool = False
