from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

from recovery.models import ScanCancelled, ScanResult
from recovery.signatures import Signature, signatures_for
from recovery.source_io import open_recovery_source
from recovery.windows_volume import (
    is_windows_volume_device_path,
    windows_volume_size,
)


def validate_candidate(signature: Signature, data: bytes) -> tuple[str, bool]:
    if signature.extension == "jpg":
        complete = data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9")
        return ("signature-bounded" if complete else "partial", complete)
    if signature.extension == "png":
        complete = b"IEND\xaeB`\x82" in data[-64:]
        return ("signature-bounded" if complete else "partial", complete)
    if signature.extension == "pdf":
        complete = data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]
        return ("signature-bounded" if complete else "partial", complete)
    if signature.extension in {"zip", "docx", "xlsx", "pptx"}:
        complete = data.startswith(b"PK\x03\x04") and data.endswith(b"PK\x05\x06")
        return ("signature-bounded" if complete else "partial", complete)
    if signature.extension == "sqlite":
        complete = len(data) >= 100 and data.startswith(b"SQLite format 3\x00")
        return ("signature-bounded" if complete else "partial", complete)
    if signature.extension in {"mkv", "mp4", "mov", "m4v", "m4a", "flac", "7z", "gz", "tar", "exe", "rar", "bmp", "tiff", "heic", "mp3", "aac", "ogg", "txt", "webp", "wav", "avi", "gif", "rtf"}:
        return ("unverified", False)
    return ("unverified", False)


class RecoveryEngine:
    def __init__(self, chunk_size: int = 8 * 1024 * 1024, overlap_size: int = 1024 * 1024) -> None:
        self.chunk_size = chunk_size
        self.overlap_size = overlap_size
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def scan(
        self,
        source: str,
        file_type: str,
        progress: Callable[[float, str, int], None] | None = None,
    ) -> Iterator[ScanResult]:
        is_volume = is_windows_volume_device_path(source)
        if is_volume:
            size = windows_volume_size(source)
        else:
            source_path = Path(source)
            if not source_path.exists():
                raise FileNotFoundError("The selected source no longer exists.")
            size = source_path.stat().st_size
        if size <= 0:
            raise OSError("The selected source is empty or is not readable as a file.")

        found = 0
        bytes_read = 0
        signatures = signatures_for(file_type)
        seen_offsets: set[int] = set()
        buffer = b""
        buffer_offset = 0
        retained_bytes = max(
            self.overlap_size,
            max(
                (len(header) + (len(signature.footer) if signature.footer else 0)
                 for signature in signatures
                 for header in signature.headers),
                default=1,
            ),
        )

        with open_recovery_source(source) as stream:
            absolute_offset = 0
            while not self.cancel_event.is_set():
                chunk = stream.read(self.chunk_size)
                if not chunk:
                    break
                buffer += chunk
                for signature in signatures:
                    for header in signature.headers:
                        start = 0
                        while True:
                            rel = buffer.find(header, start)
                            if rel < 0:
                                break
                            absolute = buffer_offset + rel
                            if absolute in seen_offsets:
                                start = rel + 1
                                continue
                            start = rel + len(header)
                            end = len(buffer)
                            if signature.footer:
                                footer_rel = buffer.find(signature.footer, rel + len(header))
                                if footer_rel >= 0:
                                    end = footer_rel + len(signature.footer)
                            else:
                                end = min(len(buffer), rel + min(signature.max_size, 16 * 1024 * 1024))

                            candidate = buffer[rel:end]
                            if len(candidate) < len(header):
                                continue
                            status, intact = validate_candidate(signature, candidate)
                            if status == "partial" and not intact:
                                continue
                            seen_offsets.add(absolute)

                            found += 1
                            extension = signature.extension
                            digest = hashlib.sha256(candidate).hexdigest()
                            yield ScanResult(
                                path=None,
                                source_path=source,
                                name=f"recovered_{found:05d}.{extension}",
                                extension=extension,
                                size=len(candidate),
                                offset=absolute,
                                confidence=status,
                                sha256=digest,
                                mode="recovered",
                            )

                absolute_offset += len(chunk)
                bytes_read += len(chunk)
                buffer = buffer[-retained_bytes:]
                buffer_offset = absolute_offset - len(buffer)
                seen_offsets = {
                    offset for offset in seen_offsets if offset >= buffer_offset
                }
                if progress:
                    progress(min(bytes_read / size, 1.0), "Scanning source...", found)

        if self.cancel_event.is_set():
            raise ScanCancelled

    @staticmethod
    def save_candidate(candidate: ScanResult, destination: str) -> Path:
        if (
            candidate.mode != "recovered"
            or candidate.source_path is None
            or candidate.offset is None
            or candidate.sha256 is None
        ):
            raise ValueError("This result is not a recoverable disk-image candidate.")

        folder = Path(destination) / candidate.extension
        folder.mkdir(parents=True, exist_ok=True)
        output = folder / candidate.name
        counter = 1
        while output.exists():
            output = folder / f"{Path(candidate.name).stem}_{counter}{Path(candidate.name).suffix}"
            counter += 1

        output_created = False
        digest = hashlib.sha256()
        try:
            with open_recovery_source(candidate.source_path) as source_file:
                source_file.seek(candidate.offset)
                with output.open("xb") as recovered:
                    output_created = True
                    remaining = candidate.size
                    while remaining:
                        chunk = source_file.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise OSError("The source image ended before this candidate could be saved.")
                        recovered.write(chunk)
                        digest.update(chunk)
                        remaining -= len(chunk)

            if digest.hexdigest() != candidate.sha256:
                raise OSError("The source image changed after scanning; candidate was not saved.")
        except Exception:
            if output_created:
                output.unlink(missing_ok=True)
            raise

        return output
