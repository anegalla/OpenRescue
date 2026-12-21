from __future__ import annotations

import threading
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageTk

from recovery.carving import RecoveryEngine
from recovery.file_search import ExistingFileScanner, local_scan_roots
from recovery.models import ScanCancelled, ScanResult
from recovery.result_store import ScanResultStore
from security.safe_io import validate_source_destination


ctk.set_appearance_mode("system")
ctk.set_default_color_theme("blue")


class OpenRescueApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("OpenRescue - Free Data Recovery")
        self.geometry("760x760")
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close_app)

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
        self.saving = False
        self.closing_requested = False
        self.result_store = ScanResultStore()
        self.result_page = 0
        self.page_size = 100
        self.total_found = 0
        self.directories_skipped = 0
        self.source_path: str | None = None
        self.scan_roots: tuple[Path, ...] = ()
        self.scan_mode: str | None = None
        self.scan_category = "Everything"
        self.scan_error: str | None = None
        self.result_store_error: str | None = None
        self.engine: RecoveryEngine | None = None
        self.existing_scanner: ExistingFileScanner | None = None
        self.scan_thread: threading.Thread | None = None
        self.save_thread: threading.Thread | None = None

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
        self.results_title.pack(pady=(18, 8))
        self.results_summary = ctk.CTkLabel(
            self.results_frame, text="", wraplength=660, justify="left"
        )
        self.results_summary.pack(pady=(0, 7))
        self.results_filter = ctk.CTkEntry(
            self.results_frame,
            width=660,
            placeholder_text="Filter results by file name or path",
        )
        self.results_filter.pack(pady=(0, 7))
        self.results_filter.bind("<KeyRelease>", self.on_results_filter_changed)
        self.results_list = ctk.CTkScrollableFrame(self.results_frame, width=660, height=340)
        self.results_list.pack(pady=(0, 7))
        self.results_pagination = ctk.CTkFrame(self.results_frame, fg_color="transparent")
        self.results_pagination.pack(pady=(0, 4))
        self.previous_page_btn = ctk.CTkButton(
            self.results_pagination, text="Previous", width=100, command=self.previous_page
        )
        self.previous_page_btn.grid(row=0, column=0, padx=8)
        self.page_label = ctk.CTkLabel(self.results_pagination, text="Page 0 of 0")
        self.page_label.grid(row=0, column=1, padx=8)
        self.next_page_btn = ctk.CTkButton(
            self.results_pagination, text="Next", width=100, command=self.next_page
        )
        self.next_page_btn.grid(row=0, column=2, padx=8)
        self.selection_controls = ctk.CTkFrame(self.results_frame, fg_color="transparent")
        self.select_filtered_btn = ctk.CTkButton(
            self.selection_controls,
            text="Select all filtered",
            width=150,
            command=lambda: self.set_filtered_selection(True),
        )
        self.select_filtered_btn.grid(row=0, column=0, padx=5)
        self.clear_filtered_btn = ctk.CTkButton(
            self.selection_controls,
            text="Clear filtered selection",
            width=180,
            command=lambda: self.set_filtered_selection(False),
        )
        self.clear_filtered_btn.grid(row=0, column=1, padx=5)
        self.recover_selected_btn = ctk.CTkButton(
            self.selection_controls,
            text="Recover selected",
            width=150,
            command=self.recover_selected,
        )
        self.recover_selected_btn.grid(row=0, column=2, padx=5)
        self.selection_status = ctk.CTkLabel(self.results_frame, text="")
        self.selection_status.pack(pady=(0, 2))
        self.recovery_notice = ctk.CTkLabel(
            self.results_frame,
            text="Candidates are unverified. Review names, sizes, and confidence before saving.",
            text_color="#b45309",
            wraplength=660,
        )
        self.recovery_notice.pack(pady=(0, 2))
        self.back_home_btn = ctk.CTkButton(
            self.results_frame,
            text="Back to Home",
            width=220,
            command=self.go_home,
        )
        self.back_home_btn.pack(pady=(4, 8))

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

        self.source_path = source
        self.scan_roots = ()
        self.scan_mode = "recovery"
        self.begin_scan()

    def start_existing_folder_scan(self) -> None:
        folder = filedialog.askdirectory(title="Choose a drive root or folder to search")
        if not folder:
            return
        self.scan_roots = (Path(folder),)
        self.source_path = None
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
        self.scan_mode = "existing"
        self.begin_scan()

    def begin_scan(self) -> None:
        self.scan_category = self.selected_category()
        self.result_store.clear()
        self.total_found = 0
        self.directories_skipped = 0
        self.scan_error = None
        self.result_store_error = None
        self.home_frame.pack_forget()
        self.results_frame.pack_forget()
        self.scan_frame.pack(expand=True, fill="both", padx=40, pady=40)
        self.progress_bar.set(0)
        for child in self.results_list.winfo_children():
            child.destroy()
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
        self.results_filter.delete(0, "end")
        self.result_page = 0
        self.scanning = True
        self.scan_thread = threading.Thread(target=self.run_scan, daemon=True)
        self.scan_thread.start()

    def run_scan(self) -> None:
        cancelled = False
        try:
            if self.scan_mode == "recovery":
                engine = self.engine
                if engine is None or self.source_path is None:
                    raise RuntimeError("The disk-image scan was not configured correctly.")
                for result in engine.scan(
                    self.source_path,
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
        except ScanCancelled:
            cancelled = True
        except PermissionError:
            self.scan_error = (
                "The scan could not continue because a source location was inaccessible; check drive permissions."
            )
        except Exception as error:
            self.scan_error = str(error)
        finally:
            try:
                self.result_store.commit()
            except sqlite3.Error as error:
                self.result_store_error = str(error)
            self.after(0, lambda: self.scan_complete(cancelled))

    def record_result(self, result: ScanResult) -> None:
        self.total_found += 1
        try:
            self.result_store.add(result)
        except sqlite3.Error as error:
            self.result_store_error = str(error)
            raise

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
        lines = [f"{'Candidates' if is_recovery else 'Matching files'} found: {self.total_found}."]
        if cancelled:
            lines.append("Scan stopped by user; results may be incomplete.")
        if self.directories_skipped:
            lines.append(f"Locations skipped because they were inaccessible: {self.directories_skipped}")
        if self.scan_error:
            lines.append(f"Scan issue: {self.scan_error}")
        if self.result_store_error:
            lines.append(
                f"The temporary results index failed, so results cannot be browsed: {self.result_store_error}"
            )
        if is_recovery:
            lines.extend(
                [
                    "No candidate files have been written yet. Select the ones you want to recover.",
                    "These are signature-carved candidates, not verified original files.",
                ]
            )
        else:
            lines.append(
                "These files currently exist. This search did not recover deleted files or read file contents."
            )
        lines.append("Use the filter and page controls to browse every matching result.")
        self.results_summary.configure(text="\n".join(lines))
        self.selection_controls.pack_forget()
        self.selection_status.configure(text="")
        self.recovery_notice.pack_forget()
        if is_recovery:
            self.selection_controls.pack(pady=(0, 2))
            self.recovery_notice.pack(pady=(0, 2))
        if self.result_store_error:
            self.selection_controls.pack_forget()
            self.results_filter.configure(state="disabled")
            self.page_label.configure(text="Results unavailable")
        else:
            self.results_filter.configure(state="normal")
            self.refresh_results()

    def on_results_filter_changed(self, _event: tk.Event) -> None:
        self.result_page = 0
        self.refresh_results()

    def refresh_results(self) -> None:
        if self.scan_mode not in {"recovery", "existing"}:
            return
        mode = "recovered" if self.scan_mode == "recovery" else "existing"
        query = self.results_filter.get()
        total = self.result_store.count(mode, query)
        page_count = (total + self.page_size - 1) // self.page_size
        if page_count and self.result_page >= page_count:
            self.result_page = page_count - 1
        for child in self.results_list.winfo_children():
            child.destroy()

        results = self.result_store.page(
            mode, query, self.page_size, self.result_page * self.page_size
        )
        for item in results:
            row = ctk.CTkFrame(self.results_list, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=2)
            if mode == "recovered":
                confidence = item.confidence or "unverified"
                label = f"{item.name} | {item.size:,} bytes | {confidence}"
                variable = tk.BooleanVar(value=item.selected)
                checkbox = ctk.CTkCheckBox(
                    row,
                    text=label,
                    variable=variable,
                    command=lambda item_id=item.result_id, selected=variable: self.set_candidate_selected(
                        item_id, selected.get()
                    ),
                )
                checkbox.pack(anchor="w", padx=5, pady=(4, 0))
                if item.path is not None:
                    checkbox.configure(state="disabled")
                    detail = f"Saved to: {item.path}"
                else:
                    offset = f"{item.offset:,}" if item.offset is not None else "unknown"
                    detail = (
                        f"Image offset: {offset} | "
                        f"SHA-256: {(item.sha256 or '')[:16]}"
                    )
                ctk.CTkLabel(
                    row, text=detail, wraplength=620, justify="left", anchor="w"
                ).pack(fill="x", padx=32, pady=(0, 4))
            else:
                ctk.CTkLabel(
                    row, text=item.path or item.name, wraplength=620, justify="left", anchor="w"
                ).pack(fill="x", padx=5, pady=(4, 0))
                ctk.CTkLabel(
                    row, text=f"{item.size:,} bytes", anchor="w"
                ).pack(fill="x", padx=5, pady=(0, 4))

        current_page = self.result_page + 1 if page_count else 0
        self.page_label.configure(
            text=f"Page {current_page} of {page_count} | {total:,} result(s)"
        )
        self.previous_page_btn.configure(state="normal" if self.result_page > 0 else "disabled")
        self.next_page_btn.configure(
            state="normal" if self.result_page + 1 < page_count else "disabled"
        )
        if mode == "recovered":
            selected_count = self.result_store.selected_count()
            self.selection_status.configure(text=f"{selected_count:,} candidate(s) selected.")
            self.recover_selected_btn.configure(
                state="normal" if selected_count and not self.saving else "disabled"
            )

    def set_candidate_selected(self, result_id: int | None, selected: bool) -> None:
        if result_id is not None:
            self.result_store.set_selected(result_id, selected)
            self.refresh_results()

    def set_filtered_selection(self, selected: bool) -> None:
        if self.scan_mode == "recovery":
            self.result_store.set_selection(
                "recovered", self.results_filter.get(), selected
            )
            self.refresh_results()

    def previous_page(self) -> None:
        if self.result_page > 0:
            self.result_page -= 1
            self.refresh_results()

    def next_page(self) -> None:
        self.result_page += 1
        self.refresh_results()

    def recover_selected(self) -> None:
        selected_count = self.result_store.selected_count()
        if selected_count == 0:
            messagebox.showinfo("Nothing selected", "Select one or more recovery candidates first.")
            return
        if self.source_path is None:
            messagebox.showerror("Source unavailable", "The disk-image source is no longer available.")
            return
        if not messagebox.askokcancel(
            "Recover selected candidates",
            f"Save {selected_count:,} selected candidate(s) to a different physical device? "
            "Candidates may be partial or invalid files.",
        ):
            return
        destination = filedialog.askdirectory(
            title="Choose a destination on a separate physical device"
        )
        if not destination:
            return
        try:
            validate_source_destination(self.source_path, destination)
        except (OSError, ValueError) as error:
            messagebox.showerror("Destination is not safe", str(error))
            return

        self.saving = True
        self.set_result_controls_enabled(False)
        self.selection_status.configure(text=f"Saving {selected_count:,} selected candidate(s)...")
        self.save_thread = threading.Thread(
            target=self.run_save_selected, args=(destination,), daemon=True
        )
        self.save_thread.start()

    def run_save_selected(self, destination: str) -> None:
        saved = 0
        failed = 0
        errors: list[str] = []
        try:
            for candidate in self.result_store.selected_recovery_candidates():
                try:
                    output = RecoveryEngine.save_candidate(candidate, destination)
                    if candidate.result_id is None:
                        raise RuntimeError("The selected candidate has no result identifier.")
                    self.result_store.set_saved_path(candidate.result_id, str(output))
                    saved += 1
                except Exception as error:
                    failed += 1
                    if isinstance(error, sqlite3.Error):
                        self.result_store_error = str(error)
                    if len(errors) < 10:
                        errors.append(f"{candidate.name}: {error}")
        except sqlite3.Error as error:
            self.result_store_error = str(error)
            failed += 1
            errors.append(f"Could not read the selected-results database: {error}")
        self.after(0, lambda: self.save_complete(saved, failed, errors))

    def save_complete(self, saved: int, failed: int, errors: list[str]) -> None:
        self.saving = False
        if self.closing_requested:
            self.wait_for_workers()
            return
        if self.result_store_error:
            self.results_summary.configure(
                text=f"{self.results_summary.cget('text')}\nResults database issue: {self.result_store_error}"
            )
            self.selection_controls.pack_forget()
            self.results_filter.configure(state="disabled")
            self.previous_page_btn.configure(state="disabled")
            self.next_page_btn.configure(state="disabled")
            self.select_filtered_btn.configure(state="disabled")
            self.clear_filtered_btn.configure(state="disabled")
            self.recover_selected_btn.configure(state="disabled")
            self.back_home_btn.configure(state="normal")
            self.page_label.configure(text="Results unavailable")
        else:
            self.set_result_controls_enabled(True)
            self.refresh_results()
        if failed:
            details = "\n".join(errors)
            if failed > len(errors):
                details += f"\n... and {failed - len(errors)} more failure(s)."
            messagebox.showwarning(
                "Recovery finished with issues",
                f"Saved: {saved}\nFailed: {failed}\n\n{details}",
            )
        else:
            messagebox.showinfo("Recovery complete", f"Saved {saved} selected candidate(s).")

    def set_result_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        for widget in (
            self.results_filter,
            self.previous_page_btn,
            self.next_page_btn,
            self.select_filtered_btn,
            self.clear_filtered_btn,
            self.recover_selected_btn,
            self.back_home_btn,
        ):
            widget.configure(state=state)
        for row in self.results_list.winfo_children():
            for widget in row.winfo_children():
                if isinstance(widget, ctk.CTkCheckBox):
                    widget.configure(state=state)

    def close_app(self) -> None:
        if self.closing_requested:
            return
        if self.scanning or self.saving:
            self.closing_requested = True
            if self.scanning:
                self.cancel_scan()
            self.wait_for_workers()
            return
        self.result_store.close()
        self.destroy()

    def wait_for_workers(self) -> None:
        scan_running = self.scan_thread is not None and self.scan_thread.is_alive()
        save_running = self.save_thread is not None and self.save_thread.is_alive()
        if scan_running or save_running:
            self.after(100, self.wait_for_workers)
            return
        self.result_store.close()
        self.destroy()

    def cancel_scan(self) -> None:
        if self.engine:
            self.engine.cancel()
        if self.existing_scanner:
            self.existing_scanner.cancel()
        self.status_label.configure(text="Stopping scan safely...")

    def go_home(self) -> None:
        if self.scanning or self.saving:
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
