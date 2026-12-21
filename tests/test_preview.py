import hashlib
import sys
import time
import types
import wave
import zipfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event

import av
import numpy as np
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from docx import Document
from openpyxl import Workbook
from recovery.media_player import MediaPlayer
from recovery.models import ScanResult
from recovery.preview import (
    PreviewSource,
    PreviewError,
    prepare_preview_source,
    render_pdf_page,
    render_preview,
)


def _result(path: Path, extension: str) -> ScanResult:
    return ScanResult(
        path=str(path),
        name=path.name,
        extension=extension,
        size=path.stat().st_size,
        mode="existing",
    )


def test_image_pdf_and_office_text_previews(tmp_path: Path) -> None:
    image_path = tmp_path / "photo.png"
    Image.new("RGB", (24, 16), color="blue").save(image_path)
    image_result = render_preview(
        _result(image_path, "png"), prepare_preview_source(_result(image_path, "png"))
    )
    assert image_result.kind == "image"
    assert image_result.image is not None
    assert image_result.image.size == (24, 16)

    pdf_path = tmp_path / "document.pdf"
    first_page = Image.new("RGB", (40, 30), color="white")
    second_page = Image.new("RGB", (40, 30), color="gray")
    first_page.save(
        str(pdf_path), "PDF", save_all=True, append_images=[second_page]
    )
    pdf_source = prepare_preview_source(_result(pdf_path, "pdf"))
    pdf_result = render_pdf_page(pdf_source, 1)
    assert pdf_result.kind == "pdf"
    assert pdf_result.page_count == 2
    assert pdf_result.page_number == 1
    assert pdf_result.image is not None

    docx_path = tmp_path / "document.docx"
    document = Document()
    document.add_paragraph("Preview text from a synthetic document.")
    document.save(str(docx_path))
    docx_result = render_preview(
        _result(docx_path, "docx"), prepare_preview_source(_result(docx_path, "docx"))
    )
    assert docx_result.kind == "text"
    assert "synthetic document" in docx_result.description

    xlsx_path = tmp_path / "spreadsheet.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    assert worksheet is not None
    worksheet["A1"] = "Synthetic spreadsheet text."
    workbook.save(str(xlsx_path))
    xlsx_result = render_preview(
        _result(xlsx_path, "xlsx"), prepare_preview_source(_result(xlsx_path, "xlsx"))
    )
    assert xlsx_result.kind == "text"
    assert "Synthetic spreadsheet text." in xlsx_result.description

    pptx_path = tmp_path / "presentation.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = (
        "Synthetic presentation text."
    )
    presentation.save(str(pptx_path))
    pptx_result = render_preview(
        _result(pptx_path, "pptx"), prepare_preview_source(_result(pptx_path, "pptx"))
    )
    assert pptx_result.kind == "text"
    assert "Synthetic presentation text." in pptx_result.description

def test_text_preview_and_carved_source_hash_validation(tmp_path: Path) -> None:
    text_path = tmp_path / "notes.txt"
    text_path.write_text("Synthetic preview text", encoding="utf-8")
    text_result = _result(text_path, "txt")
    preview = render_preview(text_result, prepare_preview_source(text_result))
    assert preview.kind == "text"
    assert preview.description == "Synthetic preview text"

    html_path = tmp_path / "page.html"
    html_path.write_text(
        "<p>Visible text</p><script>hidden script</script><style>hidden style</style>",
        encoding="utf-8",
    )
    html_result = render_preview(
        _result(html_path, "html"), prepare_preview_source(_result(html_path, "html"))
    )
    assert html_result.description == "Visible text"

    disk_image = tmp_path / "image.bin"
    disk_image.write_bytes(b"prefixcandidatebytes")
    candidate = ScanResult(
        path=None,
        name="recovered_00001.txt",
        extension="txt",
        size=len(b"candidatebytes"),
        mode="recovered",
        source_path=str(disk_image),
        sha256=hashlib.sha256(b"candidatebytes").hexdigest(),
        offset=len(b"prefix"),
    )
    source = prepare_preview_source(candidate)
    assert source.data == b"candidatebytes"

    changed_candidate = replace(
        candidate, sha256=hashlib.sha256(b"differentbytes").hexdigest()
    )
    with pytest.raises(PreviewError, match="changed after scanning"):
        prepare_preview_source(changed_candidate)

    zip_bomb_path = tmp_path / "large-expansion.docx"
    with zipfile.ZipFile(zip_bomb_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"A" * 3_000_000)
    zip_bomb_result = _result(zip_bomb_path, "docx")
    with pytest.raises(PreviewError, match="expands beyond"):
        render_preview(zip_bomb_result, prepare_preview_source(zip_bomb_result))


class _FakeRoot:
    def __init__(self) -> None:
        self.callbacks: list[tuple[float, Callable[[], None]]] = []

    def after(self, delay_ms: int, callback: Callable[[], None]) -> None:
        self.callbacks.append((time.monotonic() + delay_ms / 1000, callback))


class _FakeAudioOutput:
    def __init__(self, **_kwargs: object) -> None:
        self.active = False
        self.samples_written = 0
        self.first_samples: list[tuple[int, int]] = []

    def start(self) -> None:
        self.active = True

    def write(self, samples: np.ndarray) -> None:
        samples = np.asarray(samples, dtype=np.int16).reshape(-1, 2)
        self.samples_written += len(samples)
        self.first_samples.extend(
            (int(left), int(right)) for left, right in samples[:3]
        )

    def stop(self) -> None:
        self.active = False

    def close(self) -> None:
        self.active = False


class _FakePortAudioError(Exception):
    pass


def _wait_for_player(player: MediaPlayer, root: _FakeRoot) -> None:
    deadline = time.monotonic() + 5
    while (player.is_running or root.callbacks) and time.monotonic() < deadline:
        if root.callbacks:
            next_index = min(range(len(root.callbacks)), key=lambda index: root.callbacks[index][0])
            due, callback = root.callbacks.pop(next_index)
            time.sleep(max(0, due - time.monotonic()))
            callback()
        else:
            time.sleep(0.01)
    assert not player.is_running


def test_audio_preview_and_playback_without_audio_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_path = tmp_path / "tone.wav"
    with wave.open(str(audio_path), "wb") as audio_file:
        audio_file.setnchannels(2)
        audio_file.setsampwidth(2)
        audio_file.setframerate(48_000)
        samples = np.tile(np.array([1000, -2000], dtype="<i2"), 4_800)
        audio_file.writeframes(samples.tobytes())

    audio_result = _result(audio_path, "wav")
    source = prepare_preview_source(audio_result)
    audio_preview = render_preview(audio_result, source)
    assert audio_preview.kind == "audio"
    assert "Audio:" in audio_preview.description

    outputs: list[_FakeAudioOutput] = []

    def create_output(**kwargs: object) -> _FakeAudioOutput:
        output = _FakeAudioOutput(**kwargs)
        outputs.append(output)
        return output

    fake_audio = types.SimpleNamespace(
        OutputStream=create_output, PortAudioError=_FakePortAudioError
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_audio)
    statuses: list[str] = []
    root = _FakeRoot()
    player = MediaPlayer(root, source, lambda _image: None, statuses.append)
    player.start()
    _wait_for_player(player, root)

    assert statuses == ["Playback finished."]
    assert outputs[0].samples_written > 0
    assert outputs[0].first_samples[:3] == [(1000, -2000)] * 3
    assert not outputs[0].active


def test_stopping_playback_closes_audio_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_path = tmp_path / "long-tone.wav"
    with wave.open(str(audio_path), "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(48_000)
        audio_file.writeframes(b"\x00\x00" * 48_000)

    write_started = Event()
    release_write = Event()
    outputs: list[_FakeAudioOutput] = []

    class BlockingAudioOutput(_FakeAudioOutput):
        def write(self, samples: np.ndarray) -> None:
            super().write(samples)
            write_started.set()
            release_write.wait(timeout=3)

    def create_output(**kwargs: object) -> BlockingAudioOutput:
        output = BlockingAudioOutput(**kwargs)
        outputs.append(output)
        return output

    monkeypatch.setitem(
        sys.modules,
        "sounddevice",
        types.SimpleNamespace(
            OutputStream=create_output, PortAudioError=_FakePortAudioError
        ),
    )
    statuses: list[str] = []
    root = _FakeRoot()
    player = MediaPlayer(
        root,
        prepare_preview_source(_result(audio_path, "wav")),
        lambda _image: None,
        statuses.append,
    )
    player.start()
    assert write_started.wait(timeout=3)
    player.stop()
    release_write.set()
    _wait_for_player(player, root)

    assert statuses == ["Playback stopped."]
    assert outputs
    assert not outputs[0].active


def test_video_player_delivers_decoded_frames(tmp_path: Path) -> None:
    video_path = tmp_path / "synthetic.avi"
    with av.open(str(video_path), mode="w", format="avi") as container:
        stream = container.add_stream("rawvideo", rate=5)
        stream.codec_context.width = 16
        stream.codec_context.height = 16
        stream.codec_context.pix_fmt = "rgb24"
        for color in (32, 224):
            frame = av.VideoFrame.from_ndarray(
                np.full((16, 16, 3), color, dtype=np.uint8), format="rgb24"
            )
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)

    frames: list[Image.Image] = []
    statuses: list[str] = []
    root = _FakeRoot()
    player = MediaPlayer(
        root,
        PreviewSource(path=video_path, data=None),
        frames.append,
        statuses.append,
    )
    player.start()
    _wait_for_player(player, root)

    assert len(frames) == 2
    assert statuses == ["Playback finished."]
