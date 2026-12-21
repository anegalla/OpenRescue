from __future__ import annotations

import hashlib
import io
import threading
import warnings
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from itertools import islice
from pathlib import Path
from typing import BinaryIO

import av
import openpyxl
import pypdfium2 as pdfium
from PIL import Image
from pptx import Presentation
from striprtf.striprtf import rtf_to_text

from recovery.models import ScanResult
from recovery.source_io import open_recovery_source


MAX_CANDIDATE_PREVIEW_BYTES = 64 * 1024 * 1024
MAX_DOCUMENT_PREVIEW_BYTES = 64 * 1024 * 1024
MAX_TEXT_PREVIEW_BYTES = 256 * 1024
MAX_PREVIEW_TEXT_CHARACTERS = 50_000
MAX_IMAGE_PIXELS = 80_000_000
MAX_OFFICE_ARCHIVE_MEMBERS = 10_000
MAX_OFFICE_UNCOMPRESSED_BYTES = 128 * 1024 * 1024
MAX_OFFICE_COMPRESSION_RATIO = 1_000
PDFIUM_LOCK = threading.Lock()

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "gif", "bmp", "tif", "tiff", "webp", "heic"}
VIDEO_EXTENSIONS = {"mp4", "mov", "avi", "mkv", "m4v"}
AUDIO_EXTENSIONS = {"mp3", "wav", "flac", "aac", "ogg", "m4a"}
TEXT_EXTENSIONS = {
    "txt", "md", "csv", "json", "xml", "yaml", "yml", "log", "py", "c", "cpp", "h",
    "js", "ts", "java", "sql", "html", "htm",
}


class PreviewError(Exception):
    """Raised when a result cannot be previewed safely."""


@dataclass(frozen=True)
class PreviewSource:
    path: Path | None
    data: bytes | None

    def open(self) -> BinaryIO:
        if self.path is not None:
            return self.path.open("rb")
        if self.data is None:
            raise PreviewError("The preview source is unavailable.")
        return io.BytesIO(self.data)

    @property
    def size(self) -> int:
        if self.path is not None:
            return self.path.stat().st_size
        return len(self.data or b"")


@dataclass(frozen=True)
class PreviewContent:
    kind: str
    description: str
    image: Image.Image | None = None
    text: str | None = None
    page_number: int | None = None
    page_count: int | None = None


class _PlainTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_tags: list[str] = []

    def handle_starttag(self, tag: str, _attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._ignored_tags.append(tag.lower())

    def handle_endtag(self, tag: str) -> None:
        if self._ignored_tags and tag.lower() == self._ignored_tags[-1]:
            self._ignored_tags.pop()

    def handle_data(self, data: str) -> None:
        if not self._ignored_tags:
            self.parts.append(data)


def prepare_preview_source(result: ScanResult) -> PreviewSource:
    if result.path is not None:
        path = Path(result.path)
        if path.is_symlink() or not path.is_file():
            raise PreviewError("The result is no longer a regular file.")
        return PreviewSource(path=path, data=None)

    if (
        result.mode != "recovered"
        or result.source_path is None
        or result.offset is None
        or result.sha256 is None
    ):
        raise PreviewError("This result has no readable preview source.")
    if result.size <= 0 or result.size > MAX_CANDIDATE_PREVIEW_BYTES:
        raise PreviewError(
            "This candidate is too large for an in-memory preview. Recover it first, then preview the saved file."
        )

    digest = hashlib.sha256()
    chunks: list[bytes] = []
    remaining = result.size
    with open_recovery_source(result.source_path) as source:
        source.seek(result.offset)
        while remaining:
            chunk = source.read(min(1024 * 1024, remaining))
            if not chunk:
                raise PreviewError("The disk image ended before the candidate could be previewed.")
            chunks.append(chunk)
            digest.update(chunk)
            remaining -= len(chunk)

    if digest.hexdigest() != result.sha256:
        raise PreviewError("The disk image changed after scanning; this candidate cannot be previewed.")
    return PreviewSource(path=None, data=b"".join(chunks))


def render_preview(
    result: ScanResult,
    source: PreviewSource,
    page_number: int = 0,
) -> PreviewContent:
    extension = result.extension.lower()
    if extension in IMAGE_EXTENSIONS:
        return _render_image(source)
    if extension == "pdf":
        return _render_pdf(source, page_number)
    if extension in VIDEO_EXTENSIONS:
        return PreviewContent("video", _media_description(source, "video"))
    if extension in AUDIO_EXTENSIONS:
        return PreviewContent("audio", _media_description(source, "audio"))

    office_type = _office_type(source, extension)
    if office_type is not None:
        return PreviewContent("text", _render_office_text(source, office_type))
    if extension == "rtf":
        return PreviewContent("text", _render_rtf(source))
    if extension in TEXT_EXTENSIONS:
        return PreviewContent("text", _render_plain_text(source, extension))
    if extension in {"exe", "com", "bat", "cmd", "ps1", "pyw"}:
        return PreviewContent("unsupported", "Executable and script previews are disabled.")
    if extension in {"zip", "rar", "7z", "gz", "tar"}:
        return PreviewContent("unsupported", "Archive contents are not extracted in the preview.")
    return PreviewContent("unsupported", f"No in-app preview is available for .{extension or 'unknown'} files.")


def render_pdf_page(source: PreviewSource, page_number: int) -> PreviewContent:
    return _render_pdf(source, page_number)


def _render_image(source: PreviewSource) -> PreviewContent:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with source.open() as stream:
                with Image.open(stream) as image:
                    width, height = image.size
                    if width * height > MAX_IMAGE_PIXELS:
                        raise PreviewError("This image is too large to preview safely.")
                    image.seek(0)
                    image.load()
                    preview = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    preview.thumbnail((1200, 700), Image.Resampling.LANCZOS)
                    return PreviewContent(
                        "image",
                        f"{image.format or 'Image'} preview, {width:,} × {height:,} pixels.",
                        image=preview.copy(),
                    )
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise PreviewError("This image exceeds the safe preview size limit.") from error


def _render_pdf(source: PreviewSource, page_number: int) -> PreviewContent:
    if source.size > MAX_DOCUMENT_PREVIEW_BYTES:
        raise PreviewError("This PDF is too large for the in-app preview.")

    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(source.path if source.path is not None else source.data or b"")
        try:
            page_count = len(document)
            if not page_count:
                raise PreviewError("This PDF does not contain any pages.")
            if page_number < 0 or page_number >= page_count:
                raise PreviewError("The requested PDF page is out of range.")
            page = document[page_number]
            try:
                width, height = page.get_size()
                if width <= 0 or height <= 0 or width * height > 100_000_000:
                    raise PreviewError("This PDF page exceeds the safe preview size limit.")
                scale = min(1.5, 1500 / width, 950 / height)
                bitmap = page.render(scale=scale)
                try:
                    image = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
                text_page = page.get_textpage()
                try:
                    text = _limit_text(text_page.get_text_range(), "PDF text preview truncated.")
                finally:
                    text_page.close()
            finally:
                page.close()
        finally:
            document.close()
    return PreviewContent(
        "pdf",
        f"Page {page_number + 1} of {page_count}.",
        image=image,
        text=text,
        page_number=page_number,
        page_count=page_count,
    )


def _media_description(source: PreviewSource, expected_type: str) -> str:
    with source.open() as stream:
        container = av.open(stream, mode="r")
        try:
            video_stream = next(iter(container.streams.video), None)
            audio_stream = next(iter(container.streams.audio), None)
            if expected_type == "video" and video_stream is None:
                raise PreviewError("No video stream was found in this candidate.")
            if expected_type == "audio" and audio_stream is None:
                raise PreviewError("No audio stream was found in this candidate.")
            parts: list[str] = []
            if video_stream is not None:
                codec = video_stream.codec_context.name
                parts.append(
                    f"Video: {video_stream.codec_context.width} × "
                    f"{video_stream.codec_context.height} ({codec})"
                )
            if audio_stream is not None:
                parts.append(
                    f"Audio: {audio_stream.codec_context.name}, "
                    f"{audio_stream.codec_context.sample_rate} Hz"
                )
            if container.duration is not None:
                parts.append(f"Duration: {container.duration / av.time_base:.1f} seconds")
            return "; ".join(parts) or "Media stream found."
        finally:
            container.close()


def _office_type(source: PreviewSource, extension: str) -> str | None:
    if extension in {"docx", "xlsx", "pptx"}:
        return extension
    if extension != "zip":
        return None
    try:
        with source.open() as stream:
            with zipfile.ZipFile(stream) as archive:
                infos = archive.infolist()
    except (OSError, zipfile.BadZipFile):
        return None
    if len(infos) > MAX_OFFICE_ARCHIVE_MEMBERS:
        raise PreviewError("This Office archive contains too many entries to preview safely.")
    names = {item.filename for item in infos}
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    if "ppt/presentation.xml" in names:
        return "pptx"
    return None


def _render_office_text(source: PreviewSource, office_type: str) -> str:
    if source.size > MAX_DOCUMENT_PREVIEW_BYTES:
        raise PreviewError("This Office file is too large for the in-app preview.")
    _validate_office_archive(source)
    if office_type == "docx":
        from docx import Document

        with source.open() as stream:
            document = Document(stream)
            parts: list[str] = []
            for paragraph in document.paragraphs:
                text = paragraph.text
                if text:
                    parts.append(str(text))
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(str(cell.text) for cell in row.cells))
        return _limit_text("\n".join(parts), "Document text preview truncated.")
    if office_type == "xlsx":
        with source.open() as stream:
            workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True)
            try:
                parts: list[str] = []
                for sheet in workbook.worksheets[:3]:
                    parts.append(f"[{sheet.title}]")
                    for row in sheet.iter_rows(max_row=40, max_col=16, values_only=True):
                        values = [str(value) if value is not None else "" for value in row]
                        if any(values):
                            parts.append(" | ".join(values))
                return _limit_text("\n".join(parts), "Spreadsheet preview truncated.")
            finally:
                workbook.close()
    if office_type == "pptx":
        with source.open() as stream:
            presentation = Presentation(stream)
            parts: list[str] = []
            for index, slide in enumerate(islice(presentation.slides, 20), start=1):
                parts.append(f"[Slide {index}]")
                for shape in slide.shapes:
                    text_frame = getattr(shape, "text_frame", None)
                    if text_frame is not None:
                        text = getattr(text_frame, "text", "")
                        if isinstance(text, str) and text:
                            parts.append(text)
            return _limit_text("\n".join(parts), "Presentation text preview truncated.")
    raise PreviewError("This Office format is not supported by the in-app preview.")


def _validate_office_archive(source: PreviewSource) -> None:
    try:
        with source.open() as stream:
            with zipfile.ZipFile(stream) as archive:
                infos = archive.infolist()
    except (OSError, zipfile.BadZipFile) as error:
        raise PreviewError("This Office file is not a valid ZIP-based document.") from error
    if len(infos) > MAX_OFFICE_ARCHIVE_MEMBERS:
        raise PreviewError("This Office archive contains too many entries to preview safely.")
    total_size = 0
    for info in infos:
        total_size += info.file_size
        if (
            info.file_size > MAX_OFFICE_UNCOMPRESSED_BYTES
            or total_size > MAX_OFFICE_UNCOMPRESSED_BYTES
            or (
                info.file_size > 0
                and (
                    info.compress_size == 0
                    or info.file_size / info.compress_size > MAX_OFFICE_COMPRESSION_RATIO
                )
            )
        ):
            raise PreviewError("This Office archive expands beyond the safe preview limits.")


def _render_rtf(source: PreviewSource) -> str:
    if source.size > MAX_DOCUMENT_PREVIEW_BYTES:
        raise PreviewError("This RTF file is too large for the in-app preview.")
    with source.open() as stream:
        raw = stream.read(MAX_DOCUMENT_PREVIEW_BYTES + 1)
    text = raw.decode("utf-8-sig", errors="replace")
    return _limit_text(str(rtf_to_text(text)), "RTF text preview truncated.")


def _render_plain_text(source: PreviewSource, extension: str) -> str:
    with source.open() as stream:
        raw = stream.read(MAX_TEXT_PREVIEW_BYTES + 1)
    truncated = len(raw) > MAX_TEXT_PREVIEW_BYTES
    raw = raw[:MAX_TEXT_PREVIEW_BYTES]
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    if extension in {"html", "htm"}:
        parser = _PlainTextExtractor()
        parser.feed(text)
        text = "\n".join(part.strip() for part in parser.parts if part.strip())
    if truncated:
        text += "\n\n[Preview truncated; the original file was not changed.]"
    return _limit_text(text, "Text preview truncated.")


def _limit_text(text: str, notice: str) -> str:
    if len(text) <= MAX_PREVIEW_TEXT_CHARACTERS:
        return text
    return f"{text[:MAX_PREVIEW_TEXT_CHARACTERS]}\n\n[{notice}]"
