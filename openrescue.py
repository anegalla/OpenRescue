from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageTk

from recovery.carving import RecoveryEngine, ScanCancelled
from security.safe_io import validate_source_destination


ctk.set_appearance_mode("system")
ctk.set_default_color_theme("blue")


class OpenRescueApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("OpenRescue - Free Data Recovery")
        self.geometry("760x650")
        self.resizable(False, False)

        icon_directory = Path(__file__).resolve().parent / "resources"
        icon_ico = icon_directory / "openrescue_icon.ico"
        icon_photo = icon_directory / "openrescue_icon.jpg"
        if icon_ico.exists():
            try:
                self.iconbitmap(str(icon_ico))
            except tk.TclError:
                pass
        if icon_photo.exists():
            try:
                image = Image.open(icon_photo)
                photo = ImageTk.PhotoImage(image)
                self.iconphoto(True, photo)
                self._app_icon = photo
            except (OSError, tk.TclError):
                pass

        self.scanning = False
        self.recovered_files: list[dict] = []
        self.output_folder: str | None = None
        self.source_path: str | None = None
        self.engine: RecoveryEngine | None = None
        self.scan_thread: threading.Thread | None = None

        self.home_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.home_frame.pack(expand=True, fill="both", padx=40, pady=35)

        ctk.CTkLabel(
            self.home_frame,
            text="100% Free. No Ads. Files stay on your computer.",
            text_color="gray",
        ).pack(pady=(0, 20))
        ctk.CTkLabel(
            self.home_frame,
            text="Let's find your lost files.",
            font=ctk.CTkFont(size=28, weight="bold"),
        ).pack(pady=(0, 8))
        ctk.CTkLabel(
            self.home_frame,
            text="Stop using the affected drive before recovery.",
            text_color="#b45309",
            wraplength=620,
        ).pack(pady=(0, 24))

        buttons = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        buttons.pack()
        choices = (
            ("Recover Photos", "Photos"),
            ("Recover Videos", "Videos"),
            ("Recover Documents", "Documents"),
            ("Recover Everything", "Everything"),
        )
        for index, (label, file_type) in enumerate(choices):
            ctk.CTkButton(
                buttons,
                text=label,
                width=240,
                height=58,
                corner_radius=14,
                command=lambda kind=file_type: self.start_scan(kind),
            ).grid(row=index // 2, column=index % 2, padx=12, pady=12)

        self.scan_frame = ctk.CTkFrame(self, fg_color="transparent")
        ctk.CTkLabel(
            self.scan_frame,
            text="Scanning for recoverable files...",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).pack(pady=(35, 18))
        self.progress_bar = ctk.CTkProgressBar(self.scan_frame, width=560)
        self.progress_bar.set(0)
        self.progress_bar.pack(pady=10)
        self.status_label = ctk.CTkLabel(self.scan_frame, text="Preparing...")
        self.status_label.pack(pady=7)
        self.feed_label = ctk.CTkLabel(self.scan_frame, text="", wraplength=560)
        self.feed_label.pack(pady=8)
        self.cancel_btn = ctk.CTkButton(
            self.scan_frame, text="Cancel", fg_color="gray", command=self.cancel_scan
        )
        self.cancel_btn.pack(pady=18)

        self.results_frame = ctk.CTkFrame(self, fg_color="transparent")
        ctk.CTkLabel(
            self.results_frame,
            text="Recovery Results",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).pack(pady=(35, 18))
        self.results_summary = ctk.CTkTextbox(self.results_frame, width=560, height=330)
        self.results_summary.pack(pady=10)
        ctk.CTkButton(
            self.results_frame,
            text="Back to Home",
            width=220,
            command=self.go_home,
        ).pack(pady=12)

    def start_scan(self, file_type: str) -> None:
        warning = (
            "Important: If you have lost files, stop using the affected drive immediately. "
            "New data may overwrite deleted files and make recovery impossible.\n\n"
            "Accessing a physical disk can require elevated permissions. OpenRescue never "
            "modifies the source and never automatically saves files to it."
        )
        if not messagebox.askokcancel("Before you start", warning):
            return

        source = filedialog.askopenfilename(
            title="Select a drive image or readable source file",
            filetypes=[("All files", "*.*")],
        )
        if not source:
            return

        destination = filedialog.askdirectory(
            title="Select a destination on a separate physical device"
        )
        if not destination:
            return

        try:
            validate_source_destination(source, destination)
        except (OSError, ValueError) as error:
            messagebox.showerror("Destination is not safe", str(error))
            return

        self.source_path = source
        self.output_folder = destination
        self.recovered_files = []
        self.home_frame.pack_forget()
        self.results_frame.pack_forget()
        self.scan_frame.pack(expand=True, fill="both", padx=40, pady=40)
        self.progress_bar.set(0)
        self.status_label.configure(text="Checking the selected source...")
        self.feed_label.configure(text="")
        self.scanning = True
        self.engine = RecoveryEngine()
        self.scan_thread = threading.Thread(
            target=self.run_scan,
            args=(file_type,),
            daemon=True,
        )
        self.scan_thread.start()

    def run_scan(self, file_type: str) -> None:
        if not self.source_path or not self.output_folder:
            return

        try:
            engine = self.engine
            if engine is None:
                return
            for result in engine.scan(
                self.source_path,
                self.output_folder,
                file_type,
                progress=self.update_progress,
            ):
                self.recovered_files.append(result)
                self.after(
                    0,
                    lambda item=result: self.feed_label.configure(
                        text=f"Found: {item['name']} ({item['size'] / 1024:.1f} KB) - {item['confidence']}"
                    ),
                )
            if self.scanning:
                self.after(0, lambda: self.scan_complete(None))
        except ScanCancelled:
            self.after(0, self.go_home)
        except PermissionError:
            self.after(
                0,
                lambda: messagebox.showerror(
                    "Permission required",
                    "OpenRescue cannot access this source. On Windows, run the app as Administrator. "
                    "On macOS or Linux, grant the required disk or folder permission.",
                ),
            )
            self.after(0, self.go_home)
        except Exception as error:
            self.after(
                0,
                lambda error=error: messagebox.showerror(
                    "Scan could not start",
                    f"The source could not be read. {error}",
                ),
            )
            self.after(0, self.go_home)

    def update_progress(self, progress: float, status: str, found: int) -> None:
        self.after(
            0,
            lambda: (
                self.progress_bar.set(progress),
                self.status_label.configure(
                    text=f"{status} {int(progress * 100)}% - {found} candidate(s)"
                ),
            ),
        )

    def scan_complete(self, _error: Exception | None) -> None:
        self.scanning = False
        self.scan_frame.pack_forget()
        self.results_frame.pack(expand=True, fill="both", padx=40, pady=40)
        lines = [
            f"Candidates found: {len(self.recovered_files)}",
            f"Destination: {self.output_folder}",
            "",
            "Signature carving found these candidates:",
        ]
        for item in self.recovered_files[:300]:
            lines.append(
                f"{item['name']}  {item['size']} bytes  "
                f"{item['confidence']}  SHA-256: {item['sha256'][:12]}"
            )
        if len(self.recovered_files) > 300:
            lines.append(f"... and {len(self.recovered_files) - 300} more")
        lines.extend(
            [
                "",
                "Note: 'Signature-bounded' means only that expected marker bytes were found. "
                "It does not prove that the file is valid or opens correctly.",
                "Signature carving may miss fragmented files and filesystem metadata.",
            ]
        )
        self.results_summary.configure(state="normal")
        self.results_summary.delete("1.0", "end")
        self.results_summary.insert("1.0", "\n".join(lines))
        self.results_summary.configure(state="disabled")

    def cancel_scan(self) -> None:
        self.scanning = False
        if self.engine:
            self.engine.cancel()

    def go_home(self) -> None:
        self.scanning = False
        if self.engine:
            self.engine.cancel()
        self.scan_frame.pack_forget()
        self.results_frame.pack_forget()
        self.home_frame.pack(expand=True, fill="both", padx=40, pady=35)


def main() -> None:
    app = OpenRescueApp()
    app.mainloop()


if __name__ == "__main__":
    main()
