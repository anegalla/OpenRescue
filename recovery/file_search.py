from __future__ import annotations

import ctypes
import logging
import os
import stat
import sys
import threading
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

from recovery.models import ScanCancelled, ScanResult


logger = logging.getLogger(__name__)

EXTENSIONS_BY_CATEGORY: dict[str, frozenset[str]] = {
    "Photos": frozenset({"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "heic"}),
    "Videos": frozenset({"mp4", "mov", "avi", "mkv", "3gp", "m4v"}),
    "Documents": frozenset({"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "rtf"}),
    "Archives": frozenset({"zip", "rar", "7z", "gz", "tar"}),
    "Audio": frozenset({"mp3", "wav", "flac", "aac", "ogg", "m4a"}),
}
EXTENSIONS_BY_CATEGORY["Everything"] = frozenset().union(*EXTENSIONS_BY_CATEGORY.values())
EXTENSIONS_BY_CATEGORY["Everything"] |= frozenset(
    {
        "db", "sqlite", "exe", "py", "c", "cpp", "h", "js", "ts", "java",
        "json", "xml", "yaml", "yml", "log", "csv", "md",
    }
)

ProgressCallback = Callable[[int, int, int], None]


def local_scan_roots() -> tuple[Path, ...]:
    """Return mounted local roots that are reasonable starting points for a metadata search."""
    if os.name == "nt":
        kernel32 = ctypes.windll.kernel32
        drive_mask = kernel32.GetLogicalDrives()
        roots: list[Path] = []
        for index in range(26):
            if not drive_mask & (1 << index):
                continue
            root = f"{chr(ord('A') + index)}:\\"
            drive_type = kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
            if drive_type in (2, 3):
                roots.append(Path(root))
        return tuple(roots)

    if sys.platform == "darwin":
        volumes = Path("/Volumes")
        roots = [Path("/")]
        if volumes.is_dir():
            roots.extend(path for path in volumes.iterdir() if path.is_dir() and not path.is_symlink())
        return tuple(dict.fromkeys(roots))

    return (Path("/"),)


class ExistingFileScanner:
    """Find currently existing files by filename extension without reading their contents."""

    def __init__(self) -> None:
        self.cancel_event = threading.Event()
        self.directories_scanned = 0
        self.files_found = 0
        self.directories_skipped = 0

    def cancel(self) -> None:
        self.cancel_event.set()

    def scan(
        self,
        roots: Sequence[Path],
        file_type: str,
        progress: ProgressCallback | None = None,
    ) -> Iterator[ScanResult]:
        extensions = EXTENSIONS_BY_CATEGORY.get(file_type)
        if extensions is None:
            raise ValueError(f"Unknown file category: {file_type}")

        pending = list(roots)
        while pending and not self.cancel_event.is_set():
            directory = pending.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if self.cancel_event.is_set():
                            break
                        try:
                            entry_stat = entry.stat(follow_symlinks=False)
                            if entry.is_dir(follow_symlinks=False):
                                reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
                                file_attributes = getattr(entry_stat, "st_file_attributes", 0)
                                if file_attributes & reparse_flag or _is_pruned_system_path(Path(entry.path)):
                                    continue
                                pending.append(Path(entry.path))
                            elif entry.is_file(follow_symlinks=False):
                                suffix = Path(entry.name).suffix.lower().lstrip(".")
                                if suffix in extensions:
                                    self.files_found += 1
                                    yield ScanResult(
                                        path=entry.path,
                                        name=entry.name,
                                        extension=suffix,
                                        size=entry_stat.st_size,
                                        mode="existing",
                                    )
                        except OSError:
                            self.directories_skipped += 1
                            logger.warning("Skipped an unreadable filesystem entry.")
                self.directories_scanned += 1
            except OSError:
                self.directories_skipped += 1
                logger.warning("Skipped an unreadable directory.")

            if progress and self.directories_scanned % 32 == 0:
                progress(self.directories_scanned, self.files_found, self.directories_skipped)

        if progress:
            progress(self.directories_scanned, self.files_found, self.directories_skipped)

        if self.cancel_event.is_set():
            raise ScanCancelled


def _is_pruned_system_path(path: Path) -> bool:
    if os.name == "nt":
        return False
    normalized = os.path.normcase(os.path.abspath(path))
    excluded = {"/proc", "/sys", "/dev", "/run", "/Volumes"} if sys.platform == "darwin" else {
        "/proc", "/sys", "/dev", "/run"
    }
    return any(
        normalized == root or normalized.startswith(root + os.sep)
        for root in excluded
    )
