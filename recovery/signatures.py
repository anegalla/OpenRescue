from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Signature:
    extension: str
    headers: tuple[bytes, ...]
    footer: bytes | None
    max_size: int
    category: str


MB = 1024 * 1024

SIGNATURES: tuple[Signature, ...] = (
    Signature("jpg", (b"\xff\xd8\xff",), b"\xff\xd9", 30 * MB, "Photos"),
    Signature("png", (b"\x89PNG\r\n\x1a\n",), b"IEND\xaeB`\x82", 100 * MB, "Photos"),
    Signature("gif", (b"GIF87a", b"GIF89a"), b"\x00\x3b", 100 * MB, "Photos"),
    Signature("bmp", (b"BM",), None, 100 * MB, "Photos"),
    Signature("webp", (b"RIFF",), b"WEBP", 100 * MB, "Photos"),
    Signature("tiff", (b"II*\x00", b"MM\x00*"), None, 100 * MB, "Photos"),
    Signature("heic", (b"\x00\x00\x00\x18ftypheic", b"\x00\x00\x00\x18ftypheix", b"\x00\x00\x00\x18ftypmif1"), None, 100 * MB, "Photos"),
    Signature("mp4", (b"\x00\x00\x00\x18ftyp", b"\x00\x00\x00\x14ftyp"), None, 2000 * MB, "Videos"),
    Signature("mov", (b"\x00\x00\x00\x14ftypqt  ",), None, 2000 * MB, "Videos"),
    Signature("avi", (b"RIFF",), b"AVI ", 2000 * MB, "Videos"),
    Signature("mkv", (b"\x1a\x45\xdf\xa3",), None, 4000 * MB, "Videos"),
    Signature("m4v", (b"\x00\x00\x00\x18ftypM4V ", b"\x00\x00\x00\x18ftypm4v "), None, 2000 * MB, "Videos"),
    Signature("pdf", (b"%PDF-",), b"%%EOF", 100 * MB, "Documents"),
    Signature("docx", (b"PK\x03\x04",), b"PK\x05\x06", 100 * MB, "Documents"),
    Signature("xlsx", (b"PK\x03\x04",), b"PK\x05\x06", 100 * MB, "Documents"),
    Signature("pptx", (b"PK\x03\x04",), b"PK\x05\x06", 500 * MB, "Documents"),
    Signature("rtf", (b"{\\rtf",), b"}", 100 * MB, "Documents"),
    Signature("txt", (b"<!DOCTYPE", b"<html", b"plain text"), None, 100 * MB, "Documents"),
    Signature("zip", (b"PK\x03\x04",), b"PK\x05\x06", 500 * MB, "Archives"),
    Signature("rar", (b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01\x00"), b"\xc4", 1000 * MB, "Archives"),
    Signature("7z", (b"7z\xbc\xaf\x27\x1c",), None, 1000 * MB, "Archives"),
    Signature("gz", (b"\x1f\x8b\x08",), None, 1000 * MB, "Archives"),
    Signature("tar", (b"ustar",), None, 1000 * MB, "Archives"),
    Signature("mp3", (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"), None, 100 * MB, "Audio"),
    Signature("wav", (b"RIFF",), b"WAVE", 100 * MB, "Audio"),
    Signature("flac", (b"fLaC",), None, 100 * MB, "Audio"),
    Signature("aac", (b"\xff\xf1", b"\xff\xf9"), None, 100 * MB, "Audio"),
    Signature("ogg", (b"OggS",), None, 100 * MB, "Audio"),
    Signature("m4a", (b"\x00\x00\x00\x18ftypM4A ",), None, 100 * MB, "Audio"),
    Signature("sqlite", (b"SQLite format 3\x00",), None, 1000 * MB, "Everything"),
    Signature("exe", (b"MZ",), None, 1000 * MB, "Everything"),
)


def signatures_for(file_type: str) -> tuple[Signature, ...]:
    if file_type in ("Everything", "All"):
        return SIGNATURES
    return tuple(item for item in SIGNATURES if item.category == file_type)
