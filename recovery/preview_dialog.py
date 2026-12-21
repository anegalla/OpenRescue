from __future__ import annotations

import threading
import tkinter as tk
from collections.abc import Callable
import zipfile

import customtkinter as ctk
from PIL import Image, ImageTk
from av.error import FFmpegError
from docx.opc.exceptions import OpcError
from openpyxl.utils.exceptions import InvalidFileException
from pptx.exc import PythonPptxError
import pypdfium2 as pdfium

from recovery.media_player import MediaPlayer
from recovery.models import ScanResult
from recovery.preview import (
    PreviewContent,
    PreviewError,
    PreviewSource,
    prepare_preview_source,
    render_pdf_page,
    render_preview,
)
from recovery.windows_volume import is_windows_volume_device_path


class PreviewDialog(ctk.CTkToplevel):
    def __init__(self, master: tk.Misc, result: ScanResult) -> None:
        super().__init__(master)
        self._master = master
        self._master_destroy_binding = master.bind(
            "<Destroy>", self._on_master_destroy, add="+"
        )
        self.result = result
        self.source: PreviewSource | None = None
        self.content: PreviewContent | None = None
        self.media_player: MediaPlayer | None = None
        self._photo: ImageTk.PhotoImage | None = None
        self._closed = False

        self.title(f"Preview - {result.name}")
        self.geometry("980x800")
        self.minsize(760, 600)
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.metadata_label = ctk.CTkLabel(
            self,
            text=self._metadata_text(),
            justify="left",
            anchor="w",
            wraplength=920,
        )
        self.metadata_label.pack(fill="x", padx=18, pady=(16, 8))
        ctk.CTkLabel(
            self,
            text="Read-only preview. Recovered files are untrusted; malformed files can still exploit decoder bugs.",
            text_color="#b45309",
            wraplength=920,
        ).pack(fill="x", padx=18, pady=(0, 8))

        self.status_label = ctk.CTkLabel(self, text="Preparing preview...")
        self.status_label.pack(fill="x", padx=18, pady=(0, 6))
        self.preview_area = ctk.CTkFrame(self, fg_color="transparent")
        self.preview_area.pack(expand=True, fill="both", padx=16, pady=4)
        self.image_label = ctk.CTkLabel(self.preview_area, text="")
        self.image_label.pack(expand=True, fill="both", pady=4)
        self.text_box = ctk.CTkTextbox(self.preview_area, width=900, height=230)

        self.page_controls = ctk.CTkFrame(self, fg_color="transparent")
        self.previous_page_button = ctk.CTkButton(
            self.page_controls, text="Previous page", width=120, command=self.previous_pdf_page
        )
        self.previous_page_button.grid(row=0, column=0, padx=8)
        self.page_label = ctk.CTkLabel(self.page_controls, text="")
        self.page_label.grid(row=0, column=1, padx=8)
        self.next_page_button = ctk.CTkButton(
            self.page_controls, text="Next page", width=120, command=self.next_pdf_page
        )
        self.next_page_button.grid(row=0, column=2, padx=8)

        self.media_controls = ctk.CTkFrame(self, fg_color="transparent")
        self.play_button = ctk.CTkButton(
            self.media_controls, text="Play", width=120, command=self.toggle_media
        )
        self.play_button.pack(pady=5)
        self.close_button = ctk.CTkButton(self, text="Close", width=120, command=self.close)
        self.close_button.pack(pady=(4, 12))

        threading.Thread(target=self._load_preview, daemon=True).start()

    def _metadata_text(self) -> str:
        if self.result.mode == "existing":
            return (
                f"Current file path: {self.result.path or 'Unavailable'}\n"
                f"Size: {self.result.size:,} bytes"
            )
        source_path = self.result.source_path or "Unavailable"
        if is_windows_volume_device_path(source_path):
            source_label = f"Drive {source_path[4:6]}:"
            offset_label = "Byte offset in drive"
        else:
            source_label = f"Disk image: {source_path}"
            offset_label = "Byte offset in image"
        lines = [
            source_label,
            f"{offset_label}: {self.result.offset if self.result.offset is not None else 'Unavailable'}",
            f"Candidate size: {self.result.size:,} bytes",
            f"Generated candidate name: {self.result.name}",
            "Original file name and folder: unavailable from signature carving.",
        ]
        if self.result.path is not None:
            lines.insert(0, f"Saved candidate path: {self.result.path}")
        if self.result.confidence:
            lines.append(f"Boundary confidence: {self.result.confidence}")
        return "\n".join(lines)

    def _load_preview(self) -> None:
        try:
            source = prepare_preview_source(self.result)
            content = render_preview(self.result, source)
        except (
            PreviewError,
            OSError,
            ValueError,
            RuntimeError,
            TypeError,
            EOFError,
            KeyError,
            IndexError,
            zipfile.BadZipFile,
            FFmpegError,
            pdfium.PdfiumError,
            OpcError,
            InvalidFileException,
            PythonPptxError,
        ) as error:
            self._dispatch(self._show_error, str(error))
            return
        self._dispatch(self._show_content, source, content)

    def _show_content(self, source: PreviewSource, content: PreviewContent) -> None:
        if self._closed:
            return
        self.source = source
        self.content = content
        self.status_label.configure(text=content.description)
        if content.kind in {"image", "pdf"} and content.image is not None:
            self._show_image(content.image)
            if content.kind == "pdf":
                self.page_controls.pack(pady=(0, 5))
                page_number = content.page_number
                page_count = content.page_count
                if page_number is None or page_count is None:
                    self._show_error("PDF page information is unavailable.")
                    return
                self.page_label.configure(text=f"Page {page_number + 1} of {page_count}")
                self.previous_page_button.configure(
                    state="normal" if page_number > 0 else "disabled"
                )
                self.next_page_button.configure(
                    state="normal" if page_number + 1 < page_count else "disabled"
                )
                self._show_text(content.text or "No selectable text was found on this page.")
        elif content.kind == "text":
            self._show_text(content.description)
        elif content.kind in {"video", "audio"}:
            self.image_label.configure(
                text="Video playback ready." if content.kind == "video" else "Audio playback ready.",
                image=None,
            )
            self.media_controls.pack(pady=(0, 6))
            self.media_player = MediaPlayer(
                self,
                source,
                on_frame=self._show_image,
                on_status=self._playback_status,
            )
        else:
            self.image_label.configure(text=content.description, image=None)

    def _show_image(self, image: Image.Image) -> None:
        if self._closed:
            return
        self._photo = ImageTk.PhotoImage(image)
        self.image_label.configure(image=self._photo, text="")

    def _show_text(self, text: str) -> None:
        self.text_box.pack(expand=True, fill="both", padx=8, pady=5)
        self.text_box.configure(state="normal")
        self.text_box.delete("1.0", "end")
        self.text_box.insert("1.0", text)
        self.text_box.configure(state="disabled")

    def previous_pdf_page(self) -> None:
        self._change_pdf_page(-1)

    def next_pdf_page(self) -> None:
        self._change_pdf_page(1)

    def _change_pdf_page(self, delta: int) -> None:
        if self.source is None or self.content is None or self.content.page_number is None:
            return
        page_number = self.content.page_number + delta
        self.previous_page_button.configure(state="disabled")
        self.next_page_button.configure(state="disabled")
        self.status_label.configure(text=f"Rendering page {page_number + 1}...")
        threading.Thread(
            target=self._load_pdf_page, args=(self.source, page_number), daemon=True
        ).start()

    def _load_pdf_page(self, source: PreviewSource, page_number: int) -> None:
        try:
            content = render_pdf_page(source, page_number)
        except (PreviewError, OSError, ValueError, RuntimeError, TypeError, pdfium.PdfiumError) as error:
            self._dispatch(self._show_error, str(error))
            return
        self._dispatch(self._show_content, source, content)

    def toggle_media(self) -> None:
        player = self.media_player
        if player is None:
            return
        if player.is_running:
            player.stop()
            self.play_button.configure(text="Play")
            self.status_label.configure(text="Stopping playback...")
        else:
            self.play_button.configure(text="Stop")
            self.status_label.configure(text="Starting playback...")
            player.start()

    def _playback_status(self, status: str) -> None:
        if self._closed:
            return
        self.status_label.configure(text=status)
        if status != "Starting playback...":
            self.play_button.configure(text="Play")

    def _show_error(self, message: str) -> None:
        if not self._closed:
            self.status_label.configure(text=f"Preview unavailable: {message}")

    def _on_master_destroy(self, event: tk.Event) -> None:
        if event.widget is self._master:
            self.close()

    def _dispatch(self, callback: Callable[..., None], *args: object) -> None:
        if self._closed:
            return
        try:
            self.after(0, lambda: callback(*args))
        except tk.TclError:
            self._closed = True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.media_player is not None:
            self.media_player.stop()
        try:
            self._master.unbind("<Destroy>", self._master_destroy_binding)
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass
