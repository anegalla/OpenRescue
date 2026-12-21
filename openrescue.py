from __future__ import annotations

import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageTk

from recovery.carving import RecoveryEngine
from recovery.file_search import ExistingFileScanner, local_scan_roots
from recovery.models import ScanCancelled, ScanResult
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
        self.scan_results: list[ScanResult] = []
        self.total_found = 0
        self.directories_skipped = 0
        self.output_folder: str | None = None
        self.source_path: str | None = None
        self.scan_roots: tuple[Path, ...] = ()
        self.scan_mode: str | None = None
        self.scan_category = "Everything"
        self.scan_error: str | None = None
        self.engine: RecoveryEngine | None = None
        self.existing_scanner: ExistingFileScanner | None = None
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
            text="Pick what you want to scan. Deleted-file recovery and finding existing files are different.",
            wraplength=640,
        ).pack(pady=(0, 12))
        self.category_choice = ctk.CTkOptionMenu(
            self.home_frame,
            values=["Everything", "Photos", "Videos", "Documents", "Audio", "Archives"],
        )
        self.category_choice.set("Everything")
        self.category_choice.pack(pady=(0, 18))

        buttons = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        buttons.pack()
        ctk.CTkButton(
            buttons,
            text="Recover deleted files from a disk image",
            width=520,
            height=58,
            command=self.start_image_recovery,
        ).grid(row=0, column=0, padx=12, pady=10)
        ctk.CTkButton(
            buttons,
            text="Find existing files on a selected drive or folder",
            width=520,
            height=58,
            command=self.start_existing_folder_scan,
        ).grid(row=1, column=0, padx=12, pady=10)
        ctk.CTkButton(
            buttons,
            text="Find existing files across all detected drives",
            width=520,
            height=58,
            fg_color="#355b7d",
            command=self.start_all_drives_scan,
        ).grid(row=2, column=0, padx=12, pady=10)
        ctk.CTkLabel(
            self.home_frame,
            text=(
                "Deleted-file recovery currently accepts disk-image files only; live physical-drive "
                "recovery is not implemented. Existing-file search only lists files that still exist."
            ),
            text_color="#b45309",
            wraplength=640,
            justify="center",
        ).pack(pady=(18, 0))

        self.scan_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.scan_title = ctk.CTkLabel(
            self.scan_frame,
            text="Scanning...",
            font=ctk.CTkFont(size=24, weight="bold"),
        )
        self.scan_title.pack(pady=(35, 18))
        self.progress_bar = ctk.CTkProgressBar(self.scan_frame, width=560)
        self.progress_bar.set(0)
        self.progress_bar.pack(pady=10)
        self.status_label = ctk.CTkLabel(self.scan_frame, text="Preparing...")
        self.status_label.pack(pady=7)
        self.feed_label = ctk.CTkLabel(self.scan_frame, text="", wraplength=560)
        self.feed_label.pack(pady=8)
        self.cancel_btn = ctk.CTkButton(
            self.scan_frame, text="Stop scan", fg_color="gray", command=self.cancel_scan
        )
        self.cancel_btn.pack(pady=18)

        self.results_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.results_title = ctk.CTkLabel(
            self.results_frame,
            text="Recovery Results",
            font=ctk.CTkFont(size=24, weight="bold"),
        )
        self.results_title.pack(pady=(35, 18))
        self.results_summary = ctk.CTkTextbox(self.results_frame, width=560, height=330)
        self.results_summary.pack(pady=10)
        ctk.CTkButton(
            self.results_frame,
            text="Back to Home",
            width=220,
            command=self.go_home,
        ).pack(pady=12)

    def selected_category(self) -> str:
        return self.category_choice.get()

    def start_image_recovery(self) -> None:
        warning = (
            "Deleted-file recovery is currently available only from a disk-image file, not a live drive.\n\n"
            "Stop using the affected drive immediately. Save recovered candidates to a different physical "
            "device. OpenRescue does not guarantee complete or valid recovery."
        )
        if not messagebox.askokcancel("Recover from a disk image", warning):
            return

        source = filedialog.askopenfilename(
            title="Select a disk-image file (not a drive or ordinary document)",
            filetypes=[
                ("Disk images", "*.img *.dd *.raw *.dmg *.vhd *.vhdx *.iso"),
                ("All files", "*.*"),
            ],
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
        self.scan_roots = ()
        self.scan_mode = "recovery"
        self.begin_scan()

    def start_existing_folder_scan(self) -> None:
        folder = filedialog.askdirectory(title="Choose a drive root or folder to search")
        if not folder:
            return
        self.scan_roots = (Path(folder),)
        self.source_path = None
        self.output_folder = None
        self.scan_mode = "existing"
        self.begin_scan()

    def start_all_drives_scan(self) -> None:
        roots = local_scan_roots()
        if not roots:
            messagebox.showerror("No local drives found", "OpenRescue could not find a local drive to search.")
            return
        root_list = "\n".join(str(root) for root in roots)
        warning = (
            "This searches filenames and file sizes on every detected drive. It does not read file "
            "contents and cannot find deleted files. The search may take a long time.\n\n"
            f"Drives to search:\n{root_list}\n\nContinue?"
        )
        if not messagebox.askokcancel("Search all local drives", warning):
            return
        self.scan_roots = roots
        self.source_path = None
        self.output_folder = None
        self.scan_mode = "existing"
        self.begin_scan()

    def begin_scan(self) -> None:
        self.scan_category = self.selected_category()
        self.scan_results = []
        self.total_found = 0
        self.directories_skipped = 0
        self.scan_error = None
        self.home_frame.pack_forget()
        self.results_frame.pack_forget()
        self.scan_frame.pack(expand=True, fill="both", padx=40, pady=40)
        self.progress_bar.set(0)
        if self.scan_mode == "recovery":
            self.scan_title.configure(text="Recovering candidates from disk image")
            self.progress_bar.pack(pady=10)
            self.status_label.configure(text="Checking the disk image...")
            self.cancel_btn.configure(text="Stop scan")
            self.engine = RecoveryEngine()
            self.existing_scanner = None
        else:
            self.scan_title.configure(text="Finding files that still exist")
            self.progress_bar.pack_forget()
            self.status_label.configure(text="Searching folders... no percentage estimate is available.")
            self.cancel_btn.configure(text="Stop search")
            self.engine = None
            self.existing_scanner = ExistingFileScanner()
        self.feed_label.configure(text="")
        self.scanning = True
        self.scan_thread = threading.Thread(target=self.run_scan, daemon=True)
        self.scan_thread.start()

    def run_scan(self) -> None:
        try:
            if self.scan_mode == "recovery":
                engine = self.engine
                if engine is None or self.source_path is None or self.output_folder is None:
                    raise RuntimeError("The disk-image scan was not configured correctly.")
                for result in engine.scan(
                    self.source_path,
                    self.output_folder,
                    self.scan_category,
                    progress=self.update_recovery_progress,
                ):
                    self.record_result(result)
            else:
                scanner = self.existing_scanner
                if scanner is None:
                    raise RuntimeError("The existing-file search was not configured correctly.")
                for result in scanner.scan(
                    self.scan_roots,
                    self.scan_category,
                    progress=self.update_existing_progress,
                ):
                    self.record_result(result)
                self.directories_skipped = scanner.directories_skipped
            self.after(0, lambda: self.scan_complete(cancelled=False))
        except ScanCancelled:
            self.after(0, lambda: self.scan_complete(cancelled=True))
        except PermissionError:
            self.scan_error = (
                "Some source locations could not be accessed. OpenRescue continued where possible; "
                "check drive permissions."
            )
            self.after(0, lambda: self.scan_complete(cancelled=False))
        except Exception as error:
            self.scan_error = str(error)
            self.after(0, lambda: self.scan_complete(cancelled=False))

    def record_result(self, result: ScanResult) -> None:
        self.total_found += 1
        if len(self.scan_results) < 2000:
            self.scan_results.append(result)

    def update_recovery_progress(self, progress: float, status: str, found: int) -> None:
        self.total_found = found
        self.after(
            0,
            lambda: (
                self.progress_bar.set(progress),
                self.status_label.configure(
                    text=f"{status} {int(progress * 100)}% - {found} candidate(s)"
                ),
            ),
        )

    def update_existing_progress(self, directories: int, found: int, skipped: int) -> None:
        self.total_found = found
        self.directories_skipped = skipped
        self.after(
            0,
            lambda: self.status_label.configure(
                text=f"Searching... {directories} folders checked, {found} files found, {skipped} locations skipped"
            ),
        )

    def scan_complete(self, cancelled: bool) -> None:
        self.scanning = False
        self.scan_frame.pack_forget()
        self.results_frame.pack(expand=True, fill="both", padx=40, pady=40)
        is_recovery = self.scan_mode == "recovery"
        heading = "Recovery candidates" if is_recovery else "Existing files found"
        self.results_title.configure(text=heading)
        lines = [
            heading,
            f"{'Candidates' if is_recovery else 'Matching files'} found: {self.total_found}",
        ]
        if self.total_found > len(self.scan_results):
            lines.append(f"Showing first {len(self.scan_results)} results.")
        if cancelled:
            lines.append("Scan stopped by user; results may be incomplete.")
        if self.directories_skipped:
            lines.append(f"Locations skipped because they were inaccessible: {self.directories_skipped}")
        if self.scan_error:
            lines.extend(["", f"Scan issue: {self.scan_error}"])
        if is_recovery:
            lines.extend(
                [
                    f"Candidate files saved to: {self.output_folder}",
                    "",
                    "These are signature-carved candidates, not verified original files.",
                ]
            )
        else:
            lines.extend(
                [
                    "",
                    "This search found files that currently exist. It did not recover deleted files or read their contents.",
                ]
            )
        lines.append("")
        for item in self.scan_results[:300]:
            if item.mode == "recovered":
                confidence = item.confidence or "unverified"
                lines.append(
                    f"{item.name} | {item.size} bytes | {confidence} | SHA-256: {(item.sha256 or '')[:12]}"
                )
            else:
                lines.append(f"{item.path} | {item.size} bytes")
        if self.total_found > 300:
            lines.append(f"... showing at most 300 of {self.total_found} found")

        self.results_summary.configure(state="normal")
        self.results_summary.delete("1.0", "end")
        self.results_summary.insert("1.0", "\n".join(lines))
        self.results_summary.configure(state="disabled")

    def cancel_scan(self) -> None:
        if self.engine:
            self.engine.cancel()
        if self.existing_scanner:
            self.existing_scanner.cancel()
        self.status_label.configure(text="Stopping scan safely...")

    def go_home(self) -> None:
        if self.scanning:
            self.cancel_scan()
            return
        self.scan_frame.pack_forget()
        self.results_frame.pack_forget()
        self.home_frame.pack(expand=True, fill="both", padx=40, pady=35)


def main() -> None:
    app = OpenRescueApp()
    app.mainloop()


if __name__ == "__main__":
    main()
