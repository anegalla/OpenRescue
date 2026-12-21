from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageTk

from recovery.carving import RecoveryEngine
from recovery.file_search import ExistingFileScanner, local_scan_roots
from recovery.models import ScanCancelled, ScanResult
from recovery.preview_dialog import PreviewDialog
from recovery.result_store import ScanResultStore
from recovery.windows_volume import (
    WindowsVolume,
    is_windows_volume_device_path,
    list_windows_volumes,
)
from security.safe_io import validate_source_destination


ctk.set_appearance_mode("system")
ctk.set_default_color_theme("blue")


class OpenRescueApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("OpenRescue - Free Data Recovery")
        self.geometry("1240x800")
        self.minsize(980, 640)
        self.resizable(True, True)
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
        self.source_display = ""
        self.scan_roots: tuple[Path, ...] = ()
        self.scan_mode: str | None = None
        self.scan_category = "Everything"
        self.scan_error: str | None = None
        self.result_store_error: str | None = None
        self.engine: RecoveryEngine | None = None
        self.existing_scanner: ExistingFileScanner | None = None
        self.scan_thread: threading.Thread | None = None
        self.save_thread: threading.Thread | None = None
        self.current_page = "home"
        self.focused_result_id: int | None = None
        self.focused_result: ScanResult | None = None
        self.recovered_only_var = tk.BooleanVar(value=False)
        self.result_row_frames: dict[int, ctk.CTkFrame] = {}
        self._build_explorer_ui()

    def _build_explorer_ui(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="ns")
        self.sidebar.grid_propagate(False)
        ctk.CTkLabel(
            self.sidebar,
            text="OpenRescue",
            font=ctk.CTkFont(size=23, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=18, pady=(22, 0))
        ctk.CTkLabel(
            self.sidebar,
            text="Data recovery",
            text_color="gray",
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 20))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        navigation = (
            ("Home", "home", self.go_home),
            ("Recover deleted", "recover", self.start_image_recovery),
            ("Find in a folder", "folder", self.start_existing_folder_scan),
            ("Search all drives", "all_drives", self.start_all_drives_scan),
            ("Results", "results", self.show_results),
        )
        for label, key, command in navigation:
            button = ctk.CTkButton(
                self.sidebar,
                text=label,
                anchor="w",
                height=40,
                fg_color="transparent",
                text_color=("gray10", "gray90"),
                hover_color=("gray85", "gray25"),
                command=command,
            )
            button.pack(fill="x", padx=10, pady=3)
            self.nav_buttons[key] = button
        self.nav_buttons["results"].configure(state="disabled")

        ctk.CTkFrame(self.sidebar, height=1, fg_color=("gray80", "gray30")).pack(
            fill="x", padx=14, pady=(18, 12)
        )
        ctk.CTkLabel(
            self.sidebar,
            text="Deleted-file recovery uses a disk image. Save recovered files to a different device.",
            justify="left",
            wraplength=170,
            text_color="gray",
        ).pack(side="bottom", fill="x", padx=16, pady=18)

        self.main_shell = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        self.main_shell.grid(row=0, column=1, sticky="nsew")
        self.main_shell.grid_rowconfigure(1, weight=1)
        self.main_shell.grid_columnconfigure(0, weight=1)

        self.toolbar = ctk.CTkFrame(self.main_shell, height=58, corner_radius=0)
        self.toolbar.grid(row=0, column=0, sticky="ew")
        self.toolbar.grid_propagate(False)
        self.location_label = ctk.CTkLabel(
            self.toolbar,
            text="Home",
            font=ctk.CTkFont(size=18, weight="bold"),
            anchor="w",
        )
        self.location_label.pack(side="left", padx=(18, 16))
        ctk.CTkLabel(self.toolbar, text="File types", text_color="gray").pack(
            side="left", padx=(4, 6)
        )
        self.category_choice = ctk.CTkOptionMenu(
            self.toolbar,
            values=["Everything", "Photos", "Videos", "Documents", "Audio", "Archives"],
            width=145,
        )
        self.category_choice.set("Everything")
        self.category_choice.pack(side="left", padx=(0, 12))
        self.results_filter = ctk.CTkEntry(
            self.toolbar,
            width=330,
            placeholder_text="Search results by name or path",
        )
        self.results_filter.pack(side="right", padx=(8, 18), pady=10)
        self.results_filter.bind("<KeyRelease>", self.on_results_filter_changed)

        self.page_container = ctk.CTkFrame(self.main_shell, fg_color="transparent")
        self.page_container.grid(row=1, column=0, sticky="nsew", padx=20, pady=18)
        self.page_container.grid_columnconfigure(0, weight=1)
        self.page_container.grid_rowconfigure(0, weight=1)

        self._build_home_page()
        self._build_scan_page()
        self._build_results_page()
        self.show_page("home")

    def _build_home_page(self) -> None:
        self.home_frame = ctk.CTkFrame(self.page_container, fg_color="transparent")
        ctk.CTkLabel(
            self.home_frame,
            text="What would you like to do?",
            font=ctk.CTkFont(size=28, weight="bold"),
            anchor="w",
        ).pack(fill="x", pady=(16, 5))
        ctk.CTkLabel(
            self.home_frame,
            text="Choose the option that matches your situation. You can review and preview results before saving anything.",
            wraplength=820,
            justify="left",
            text_color="gray",
            anchor="w",
        ).pack(fill="x", pady=(0, 18))

        task_grid = ctk.CTkFrame(self.home_frame, fg_color="transparent")
        task_grid.pack(fill="x")
        task_grid.grid_columnconfigure(0, weight=1, uniform="tasks")
        task_grid.grid_columnconfigure(1, weight=1, uniform="tasks")
        self._add_task_card(
            task_grid,
            row=0,
            column=0,
            title="Recover deleted files",
            description="Scan a disk image or a Windows drive for possible deleted-file content.",
            button_text="Choose recovery source",
            command=self.start_image_recovery,
        )
        self._add_task_card(
            task_grid,
            row=0,
            column=1,
            title="Find files that still exist",
            description="Search a folder or drive by file type. This does not recover deleted files.",
            button_text="Choose folder",
            command=self.start_existing_folder_scan,
        )
        self._add_task_card(
            task_grid,
            row=1,
            column=0,
            title="Search all detected drives",
            description="Look across local drives for matching files that are still present. This can take a while.",
            button_text="Search all drives",
            command=self.start_all_drives_scan,
            columnspan=2,
        )

        safety = ctk.CTkFrame(self.home_frame, corner_radius=10)
        safety.pack(fill="x", pady=(20, 0))
        ctk.CTkLabel(
            safety,
            text="Before recovering",
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=16, pady=(12, 3))
        ctk.CTkLabel(
            safety,
            text="Stop using the affected drive if possible. Save recovered candidates to a separate physical device. Carved names and folders cannot be reconstructed.",
            text_color="gray",
            wraplength=820,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 12))

    def _add_task_card(
        self,
        parent: ctk.CTkFrame,
        row: int,
        column: int,
        title: str,
        description: str,
        button_text: str,
        command: Callable[[], None],
        columnspan: int = 1,
    ) -> None:
        card = ctk.CTkFrame(parent, corner_radius=10)
        card.grid(
            row=row,
            column=column,
            columnspan=columnspan,
            sticky="nsew",
            padx=6,
            pady=6,
        )
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(size=17, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=16, pady=(15, 5))
        ctk.CTkLabel(
            card,
            text=description,
            text_color="gray",
            wraplength=360,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 10))
        ctk.CTkButton(
            card, text=button_text, command=command, anchor="w"
        ).pack(fill="x", padx=16, pady=(0, 15))

    def _build_scan_page(self) -> None:
        self.scan_frame = ctk.CTkFrame(self.page_container, fg_color="transparent")
        scan_card = ctk.CTkFrame(self.scan_frame, corner_radius=12)
        scan_card.pack(expand=True, fill="x", padx=50, pady=30)
        self.scan_title = ctk.CTkLabel(
            scan_card,
            text="Scanning...",
            font=ctk.CTkFont(size=24, weight="bold"),
        )
        self.scan_title.pack(pady=(38, 18))
        self.progress_bar = ctk.CTkProgressBar(scan_card, width=560)
        self.progress_bar.set(0)
        self.progress_bar.pack(pady=10)
        self.status_label = ctk.CTkLabel(scan_card, text="Preparing...")
        self.status_label.pack(pady=7)
        self.feed_label = ctk.CTkLabel(scan_card, text="", wraplength=650)
        self.feed_label.pack(pady=8)
        self.cancel_btn = ctk.CTkButton(
            scan_card, text="Stop scan", fg_color="gray", command=self.cancel_scan
        )
        self.cancel_btn.pack(pady=(14, 30))

    def _build_results_page(self) -> None:
        self.results_frame = ctk.CTkFrame(self.page_container, fg_color="transparent")
        self.results_frame.grid_columnconfigure(0, weight=1)
        self.results_frame.grid_rowconfigure(3, weight=1)
        self.results_title = ctk.CTkLabel(
            self.results_frame,
            text="Results",
            font=ctk.CTkFont(size=24, weight="bold"),
            anchor="w",
        )
        self.results_title.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.results_summary = ctk.CTkLabel(
            self.results_frame, text="", wraplength=820, justify="left", anchor="w"
        )
        self.results_summary.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        self.recovery_filter_bar = ctk.CTkFrame(self.results_frame, fg_color="transparent")
        self.recovery_filter_bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.recovered_only_checkbox = ctk.CTkCheckBox(
            self.recovery_filter_bar,
            text="Show recovered (saved) files only — off shows all candidates",
            variable=self.recovered_only_var,
            command=self.on_recovery_filter_changed,
        )
        self.recovered_only_checkbox.pack(side="left")
        self.recovery_filter_bar.grid_remove()

        workspace = ctk.CTkFrame(self.results_frame, fg_color="transparent")
        workspace.grid(row=3, column=0, sticky="nsew")
        workspace.grid_columnconfigure(0, weight=3)
        workspace.grid_columnconfigure(1, weight=1, minsize=250)
        workspace.grid_rowconfigure(0, weight=1)

        list_panel = ctk.CTkFrame(workspace, corner_radius=9)
        list_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        list_panel.grid_columnconfigure(0, weight=1)
        list_panel.grid_rowconfigure(1, weight=1)

        self.columns_header = ctk.CTkFrame(list_panel, fg_color="transparent")
        self.columns_header.grid(row=0, column=0, sticky="ew", padx=8, pady=(6, 2))
        self.columns_header.grid_columnconfigure(2, weight=3)
        self.columns_header.grid_columnconfigure(4, weight=2)
        for column, title in ((0, "Type"), (2, "Name"), (3, "Size"), (4, "Location")):
            ctk.CTkLabel(
                self.columns_header, text=title, text_color="gray", anchor="w"
            ).grid(row=0, column=column, sticky="ew", padx=5, pady=4)

        self.results_list = ctk.CTkScrollableFrame(list_panel, fg_color="transparent")
        self.results_list.grid(row=1, column=0, sticky="nsew", padx=6, pady=4)
        self.results_list.grid_columnconfigure(0, weight=1)

        self.results_pagination = ctk.CTkFrame(list_panel, fg_color="transparent")
        self.results_pagination.grid(row=2, column=0, sticky="ew", pady=(0, 5))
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

        self.selection_controls = ctk.CTkFrame(list_panel, fg_color="transparent")
        self.select_filtered_btn = ctk.CTkButton(
            self.selection_controls,
            text="Select all filtered",
            width=150,
            command=lambda: self.set_filtered_selection(True),
        )
        self.select_filtered_btn.grid(row=0, column=0, padx=4)
        self.clear_filtered_btn = ctk.CTkButton(
            self.selection_controls,
            text="Clear selection",
            width=130,
            command=lambda: self.set_filtered_selection(False),
        )
        self.clear_filtered_btn.grid(row=0, column=1, padx=4)
        self.recover_selected_btn = ctk.CTkButton(
            self.selection_controls,
            text="Save selected files",
            width=150,
            command=self.recover_selected,
        )
        self.recover_selected_btn.grid(row=0, column=2, padx=4)
        self.selection_controls.grid(row=3, column=0, sticky="ew", pady=(0, 2))
        self.selection_status = ctk.CTkLabel(list_panel, text="", anchor="w")
        self.selection_status.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 6))

        self.detail_panel = ctk.CTkFrame(workspace, corner_radius=9)
        self.detail_panel.grid(row=0, column=1, sticky="nsew")
        ctk.CTkLabel(
            self.detail_panel,
            text="Details",
            font=ctk.CTkFont(size=17, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=14, pady=(14, 10))
        self.detail_name_label = ctk.CTkLabel(
            self.detail_panel,
            text="Select a result",
            font=ctk.CTkFont(size=15, weight="bold"),
            wraplength=230,
            justify="left",
            anchor="w",
        )
        self.detail_name_label.pack(fill="x", padx=14, pady=(0, 5))
        self.detail_kind_label = ctk.CTkLabel(
            self.detail_panel, text="", text_color="gray", anchor="w"
        )
        self.detail_kind_label.pack(fill="x", padx=14, pady=(0, 8))
        self.detail_info = ctk.CTkTextbox(self.detail_panel, height=210, wrap="word")
        self.detail_info.pack(fill="x", padx=10, pady=4)
        self.detail_info.configure(state="disabled")
        self.detail_notice = ctk.CTkLabel(
            self.detail_panel,
            text="",
            wraplength=230,
            justify="left",
            text_color="#b45309",
            anchor="w",
        )
        self.detail_notice.pack(fill="x", padx=14, pady=(8, 4))
        self.preview_selected_btn = ctk.CTkButton(
            self.detail_panel,
            text="Preview",
            command=self.preview_focused_result,
            state="disabled",
        )
        self.preview_selected_btn.pack(fill="x", padx=14, pady=(8, 4))
        self.open_file_location_btn = ctk.CTkButton(
            self.detail_panel,
            text="Open file location",
            command=self.open_focused_file_location,
            state="disabled",
            fg_color="transparent",
            border_width=1,
        )
        self.open_file_location_btn.pack(fill="x", padx=14, pady=(4, 4))
        self.recovery_notice = ctk.CTkLabel(
            self.detail_panel,
            text="Candidates are unverified. Review before recovering.",
            text_color="#b45309",
            wraplength=230,
            justify="left",
        )
        self.recovery_notice.pack(fill="x", padx=14, pady=(4, 8))
        self.back_home_btn = ctk.CTkButton(
            self.detail_panel,
            text="Home",
            command=self.go_home,
            fg_color="transparent",
            border_width=1,
        )
        self.back_home_btn.pack(fill="x", padx=14, pady=(4, 14))

    def show_page(self, page: str) -> None:
        pages = {
            "home": self.home_frame,
            "scan": self.scan_frame,
            "results": self.results_frame,
        }
        frame = pages.get(page)
        if frame is None:
            raise ValueError(f"Unknown page: {page}")
        for page_frame in pages.values():
            page_frame.grid_forget()
        frame.grid(row=0, column=0, sticky="nsew")
        self.current_page = page
        location = {
            "home": "Home",
            "scan": "Home  >  Scanning",
            "results": (
                "Home  >  Recovery results"
                if self.scan_mode == "recovery"
                else "Home  >  Existing files"
            ),
        }[page]
        self.location_label.configure(text=location)
        self.results_filter.configure(
            state=(
                "normal"
                if page == "results"
                and not self.result_store_error
                and not self.saving
                else "disabled"
            )
        )
        self.category_choice.configure(
            state="normal" if page == "home" and not self.scanning and not self.saving else "disabled"
        )
        for key, button in self.nav_buttons.items():
            if key == "results" and self.scan_mode is None:
                button.configure(state="disabled", fg_color="transparent")
            elif self.scanning or self.saving:
                button.configure(state="disabled", fg_color="transparent")
            else:
                button.configure(
                    state="normal",
                    fg_color=("gray82", "gray28") if key == page else "transparent",
                )
        if self.scan_mode is not None and not self.scanning and not self.saving:
            self.nav_buttons["results"].configure(state="normal")

    def show_results(self) -> None:
        if self.scan_mode is None or self.scanning or self.saving:
            return
        self.show_page("results")

    def preview_focused_result(self) -> None:
        if self.focused_result is not None:
            PreviewDialog(self, self.focused_result)

    def selected_category(self) -> str:
        return self.category_choice.get()

    def start_image_recovery(self) -> None:
        dialog = ctk.CTkToplevel(self)
        dialog.title("Choose recovery source")
        dialog.geometry("700x540")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        dialog.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            dialog,
            text="Where should OpenRescue look for deleted files?",
            font=ctk.CTkFont(size=22, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=24, pady=(22, 6))
        ctk.CTkLabel(
            dialog,
            text="Choose a disk image, or scan a Windows drive directly. The source is read-only; save recovered files to another physical drive.",
            wraplength=640,
            justify="left",
            text_color="gray",
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 12))

        image_card = ctk.CTkFrame(dialog, corner_radius=10)
        image_card.grid(row=2, column=0, sticky="ew", padx=20, pady=8)
        ctk.CTkLabel(
            image_card,
            text="Disk image",
            font=ctk.CTkFont(size=17, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            image_card,
            text="Use an image file (.img, .dd, .raw, .dmg, .vhd, .vhdx, or .iso).",
            text_color="gray",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkButton(
            image_card,
            text="Choose disk image...",
            command=lambda: self.choose_disk_image(dialog),
        ).pack(anchor="w", padx=16, pady=(0, 14))

        volume_card = ctk.CTkFrame(dialog, corner_radius=10)
        volume_card.grid(row=3, column=0, sticky="ew", padx=20, pady=8)
        ctk.CTkLabel(
            volume_card,
            text="Windows drive or partition",
            font=ctk.CTkFont(size=17, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 4))
        if os.name == "nt":
            try:
                volumes = list_windows_volumes()
            except OSError as error:
                messagebox.showerror(
                    "Could not list Windows drives", str(error), parent=dialog
                )
                volumes = []
            if volumes:
                volume_by_name = {volume.display_name: volume for volume in volumes}
                selector = ctk.CTkOptionMenu(
                    volume_card,
                    values=["Select a drive"] + list(volume_by_name),
                    width=390,
                )
                selector.set("Select a drive")
                selector.pack(anchor="w", padx=16, pady=(2, 8))
                scan_volume_btn = ctk.CTkButton(
                    volume_card,
                    text="Scan selected drive",
                    state="disabled",
                    command=lambda: self.start_volume_recovery(
                        dialog, volume_by_name.get(selector.get())
                    ),
                )
                scan_volume_btn.pack(anchor="w", padx=16, pady=(0, 14))
                selector.configure(
                    command=lambda value: scan_volume_btn.configure(
                        state="normal" if value in volume_by_name else "disabled"
                    )
                )
            else:
                ctk.CTkLabel(
                    volume_card,
                    text="No fixed or removable Windows drives could be read. You can still choose a disk image.",
                    text_color="gray",
                    wraplength=620,
                    justify="left",
                    anchor="w",
                ).pack(fill="x", padx=16, pady=(4, 14))
        else:
            ctk.CTkLabel(
                volume_card,
                text="Direct drive scanning is currently available on Windows only. You can still choose a disk image.",
                text_color="gray",
                wraplength=620,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(4, 14))

        ctk.CTkButton(
            dialog,
            text="Cancel",
            fg_color="transparent",
            border_width=1,
            command=dialog.destroy,
        ).grid(row=4, column=0, sticky="e", padx=24, pady=(8, 18))

    def choose_disk_image(self, dialog: ctk.CTkToplevel) -> None:
        warning = (
            "This scans a disk-image file for possible deleted-file content. It does not open a live drive.\n\n"
            "Stop using the affected drive if possible. Save recovered candidates to a different physical "
            "device. Candidates may be partial or invalid."
        )
        if not messagebox.askokcancel("Recover from a disk image", warning, parent=dialog):
            return
        source = filedialog.askopenfilename(
            title="Select a disk-image file",
            filetypes=[
                ("Disk images", "*.img *.dd *.raw *.dmg *.vhd *.vhdx *.iso"),
                ("All files", "*.*"),
            ],
            parent=dialog,
        )
        if not source:
            return

        dialog.destroy()
        self.source_path = source
        self.source_display = f"Disk image: {source}"
        self.scan_roots = ()
        self.scan_mode = "recovery"
        self.begin_scan()

    def start_volume_recovery(
        self, dialog: ctk.CTkToplevel, volume: WindowsVolume | None
    ) -> None:
        if volume is None:
            return
        warning = (
            f"OpenRescue will read raw bytes from {volume.display_name} without writing to that drive. "
            "This can take a long time. Windows may require OpenRescue to run as administrator.\n\n"
            "Stop using the affected drive if possible. Recover files only to a different physical drive. "
            "Candidates are not guaranteed to be complete or valid."
        )
        if not messagebox.askokcancel("Scan this drive read-only?", warning, parent=dialog):
            return

        dialog.destroy()
        self.source_path = volume.device_path
        self.source_display = f"{volume.root} ({volume.label})"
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
        self.scanning = True
        self.focused_result = None
        self.focused_result_id = None
        self.results_filter.configure(state="normal")
        self.results_filter.delete(0, "end")
        self.result_page = 0
        self.show_page("scan")
        self.progress_bar.set(0)
        for child in self.results_list.winfo_children():
            child.destroy()
        self.result_row_frames.clear()
        if self.scan_mode == "recovery":
            self.scan_title.configure(text=f"Recovering candidates from {self.source_display}")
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
            if is_windows_volume_device_path(self.source_path or ""):
                self.scan_error = (
                    "Windows denied raw drive access. Run OpenRescue as administrator and try again. "
                    "The drive was not opened for writing."
                )
            else:
                self.scan_error = (
                    "The scan could not continue because the source was inaccessible; check file permissions."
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
        is_recovery = self.scan_mode == "recovery"
        heading = "Recovery candidates" if is_recovery else "Existing files found"
        self.results_title.configure(text=heading)
        lines = [f"{'Candidates' if is_recovery else 'Matching files'} found: {self.total_found}."]
        if is_recovery and self.source_display:
            lines.insert(0, f"Source: {self.source_display} (read-only)")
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
        lines.append("Choose a row to see its details. Use the search box to narrow the list.")
        self.results_summary.configure(text="\n".join(lines))
        self.selection_controls.grid_remove()
        self.selection_status.configure(text="")
        if is_recovery:
            self.recovered_only_var.set(False)
            self.recovered_only_checkbox.configure(state="normal")
            self.recovery_filter_bar.grid()
            self.selection_controls.grid()
            self.recovery_notice.pack(
                fill="x", padx=14, pady=(4, 8), before=self.back_home_btn
            )
        else:
            self.recovery_filter_bar.grid_remove()
            self.recovery_notice.pack_forget()
        if self.result_store_error:
            self.selection_controls.grid_remove()
            self.results_filter.configure(state="disabled")
            self.recovered_only_checkbox.configure(state="disabled")
            self.previous_page_btn.configure(state="disabled")
            self.next_page_btn.configure(state="disabled")
            self.select_filtered_btn.configure(state="disabled")
            self.clear_filtered_btn.configure(state="disabled")
            self.recover_selected_btn.configure(state="disabled")
            self.page_label.configure(text="Results unavailable")
        else:
            self.results_filter.configure(state="normal")
        self.show_page("results")
        if not self.result_store_error:
            self.refresh_results()

    def on_results_filter_changed(self, _event: tk.Event) -> None:
        self.result_page = 0
        self.refresh_results()

    def refresh_results(self) -> None:
        if self.scan_mode not in {"recovery", "existing"}:
            return
        mode = "recovered" if self.scan_mode == "recovery" else "existing"
        query = self.results_filter.get()
        recovered_only = mode == "recovered" and self.recovered_only_var.get()
        retained_id = self.focused_result_id
        total = self.result_store.count(mode, query, recovered_only)
        page_count = (total + self.page_size - 1) // self.page_size
        if page_count and self.result_page >= page_count:
            self.result_page = page_count - 1
        for child in self.results_list.winfo_children():
            child.destroy()
        self.result_row_frames.clear()

        results = self.result_store.page(
            mode,
            query,
            self.page_size,
            self.result_page * self.page_size,
            recovered_only,
        )
        for row_index, item in enumerate(results):
            row = ctk.CTkFrame(self.results_list, corner_radius=6)
            row.grid(row=row_index, column=0, sticky="ew", padx=2, pady=2)
            row.grid_columnconfigure(2, weight=3)
            row.grid_columnconfigure(4, weight=2)
            self.result_row_frames[self._result_key(item)] = row

            ctk.CTkLabel(
                row,
                text=(item.extension.upper()[:4] or "FILE"),
                width=40,
                height=28,
                corner_radius=5,
                fg_color=("gray85", "gray25"),
                font=ctk.CTkFont(size=10, weight="bold"),
            ).grid(row=0, column=0, padx=(8, 2), pady=8)
            if mode == "recovered":
                variable = tk.BooleanVar(value=item.selected)
                checkbox = ctk.CTkCheckBox(
                    row,
                    text="",
                    width=20,
                    variable=variable,
                    command=lambda result=item, selected=variable: self.toggle_candidate_selection(
                        result, selected.get()
                    ),
                )
                checkbox.grid(row=0, column=1, padx=4, pady=8)
                if item.path is not None:
                    checkbox.configure(state="disabled")
            else:
                ctk.CTkLabel(row, text="", width=20).grid(row=0, column=1, padx=4)

            ctk.CTkButton(
                row,
                text=item.name,
                anchor="w",
                fg_color="transparent",
                text_color=("gray10", "gray90"),
                hover_color=("gray85", "gray25"),
                command=lambda result=item: self.select_result(result),
            ).grid(row=0, column=2, sticky="ew", padx=4, pady=4)
            ctk.CTkLabel(
                row, text=self._format_file_size(item.size), anchor="w"
            ).grid(row=0, column=3, sticky="w", padx=8)
            ctk.CTkLabel(
                row,
                text=self._result_location_summary(item, mode),
                anchor="w",
                text_color="gray",
                wraplength=260,
            ).grid(row=0, column=4, sticky="ew", padx=(4, 10))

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
            if recovered_only:
                self.selection_status.configure(
                    text=f"Showing {total:,} recovered/saved file(s). Turn off the filter to select candidates."
                )
                self.select_filtered_btn.configure(state="disabled")
                self.clear_filtered_btn.configure(state="disabled")
            else:
                self.selection_status.configure(
                    text=f"{selected_count:,} candidate(s) selected."
                )
                selection_state = "disabled" if self.saving else "normal"
                self.select_filtered_btn.configure(state=selection_state)
                self.clear_filtered_btn.configure(state=selection_state)
            self.recover_selected_btn.configure(
                state=(
                    "normal"
                    if selected_count and not self.saving and not recovered_only
                    else "disabled"
                )
            )
        if not results:
            ctk.CTkLabel(
                self.results_list,
                text=(
                    "No recovered files match this search."
                    if recovered_only and query
                    else "No recovered files yet. Turn off the filter to see all candidates."
                    if recovered_only
                    else "No matching files. Try another file type or clear the search."
                    if query
                    else "No files were found in this scan."
                ),
                text_color="gray",
            ).grid(row=0, column=0, sticky="ew", padx=20, pady=30)
            self.select_result(None)
            return
        focused = next(
            (item for item in results if self._result_key(item) == retained_id),
            results[0],
        )
        self.select_result(focused)

    def on_recovery_filter_changed(self) -> None:
        if self.scan_mode != "recovery" or self.saving:
            return
        self.result_page = 0
        self.refresh_results()

    @staticmethod
    def _result_key(item: ScanResult) -> int:
        return item.result_id if item.result_id is not None else id(item)

    @staticmethod
    def _format_file_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if value < 1024 or unit == "TB":
                return f"{value:,.0f} {unit}" if unit == "B" else f"{value:,.1f} {unit}"
            value /= 1024
        return f"{size:,} B"

    @staticmethod
    def _result_location_summary(item: ScanResult, mode: str) -> str:
        if mode == "recovered":
            if item.path is not None:
                return str(Path(item.path).parent)
            if item.source_path and is_windows_volume_device_path(item.source_path):
                source_name = f"Drive {item.source_path[4:6]}:"
            else:
                source_name = Path(item.source_path).name if item.source_path else "Disk image"
            offset = f"0x{item.offset:X}" if item.offset is not None else "unknown offset"
            return f"{source_name} at {offset}"
        return str(Path(item.path).parent) if item.path else "Location unavailable"

    def select_result(self, item: ScanResult | None) -> None:
        for row in self.result_row_frames.values():
            row.configure(fg_color=("gray96", "gray17"))
        self.focused_result = item
        self.focused_result_id = self._result_key(item) if item is not None else None
        if item is None:
            self.detail_name_label.configure(text="No result selected")
            self.detail_kind_label.configure(text="")
            self.detail_info.configure(state="normal")
            self.detail_info.delete("1.0", "end")
            self.detail_info.configure(state="disabled")
            self.detail_notice.configure(text="")
            self.preview_selected_btn.configure(state="disabled")
            self.open_file_location_btn.configure(state="disabled")
            return

        row = self.result_row_frames.get(self._result_key(item))
        if row is not None:
            row.configure(fg_color=("gray86", "gray27"))
        is_recovery = item.mode == "recovered"
        self.detail_name_label.configure(text=item.name)
        self.detail_kind_label.configure(
            text=(
                "Recovered file"
                if is_recovery and item.path is not None
                else "Recovery candidate"
                if is_recovery
                else "Existing file"
            )
        )
        details = [f"Type: .{item.extension}", f"Size: {item.size:,} bytes"]
        if is_recovery:
            source_label = (
                "Scanned volume"
                if item.source_path and is_windows_volume_device_path(item.source_path)
                else "Disk image"
            )
            details.extend(
                [
                    f"{source_label}: "
                    f"{self.source_display or item.source_path or 'Unavailable'}",
                    f"Byte offset: {item.offset if item.offset is not None else 'Unavailable'}",
                    f"Boundary confidence: {item.confidence or 'unverified'}",
                ]
            )
            if item.path is not None:
                details.insert(0, f"Saved to: {item.path}")
            self.detail_notice.configure(
                text="The original deleted name and folder cannot be recovered by signature carving."
            )
        else:
            details.append(f"Current path: {item.path or 'Unavailable'}")
            self.detail_notice.configure(
                text="This file currently exists. Preview is read-only."
            )
        self.detail_info.configure(state="normal")
        self.detail_info.delete("1.0", "end")
        self.detail_info.insert("1.0", "\n".join(details))
        self.detail_info.configure(state="disabled")
        self.preview_selected_btn.configure(state="normal")
        self.open_file_location_btn.configure(
            state="normal" if item.path is not None else "disabled"
        )

    def open_focused_file_location(self) -> None:
        item = self.focused_result
        if item is None or item.path is None:
            return
        folder = str(Path(item.path).parent)
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer.exe", folder])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError as error:
            messagebox.showerror(
                "Could not open file location",
                f"The file is saved at:\n{item.path}\n\n{error}",
            )

    def toggle_candidate_selection(self, item: ScanResult, selected: bool) -> None:
        self.select_result(item)
        self.set_candidate_selected(item.result_id, selected)

    def set_candidate_selected(self, result_id: int | None, selected: bool) -> None:
        if result_id is not None:
            self.result_store.set_selected(result_id, selected)
            self.refresh_results()

    def set_filtered_selection(self, selected: bool) -> None:
        if self.scan_mode == "recovery" and not self.recovered_only_var.get():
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
            "Save selected candidates",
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
        self.after(0, lambda: self.save_complete(saved, failed, errors, destination))

    def save_complete(
        self, saved: int, failed: int, errors: list[str], destination: str
    ) -> None:
        self.saving = False
        if self.closing_requested:
            self.wait_for_workers()
            return
        if saved:
            self.results_summary.configure(
                text=(
                    f"{self.results_summary.cget('text')}\n"
                    f"Saved {saved:,} file(s) under: {destination}"
                )
            )
        if self.result_store_error:
            self.results_summary.configure(
                text=f"{self.results_summary.cget('text')}\nResults database issue: {self.result_store_error}"
            )
            self.selection_controls.grid_remove()
            self.results_filter.configure(state="disabled")
            self.previous_page_btn.configure(state="disabled")
            self.next_page_btn.configure(state="disabled")
            self.select_filtered_btn.configure(state="disabled")
            self.clear_filtered_btn.configure(state="disabled")
            self.recover_selected_btn.configure(state="disabled")
            self.back_home_btn.configure(state="normal")
            self.page_label.configure(text="Results unavailable")
            self.show_page("results")
        else:
            self.set_result_controls_enabled(True)
            self.refresh_results()
        if failed:
            details = "\n".join(errors)
            if failed > len(errors):
                details += f"\n... and {failed - len(errors)} more failure(s)."
            messagebox.showwarning(
                "Recovery finished with issues",
                f"Saved: {saved}\nFailed: {failed}\nOutput folder: {destination}\n\n{details}",
            )
        else:
            messagebox.showinfo(
                "Recovery complete",
                f"Saved {saved} selected candidate(s).\n\n"
                f"Output folder: {destination}\n"
                "Files are organized into subfolders by file type. Select a saved result and use "
                "Open file location to find it.",
            )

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
            self.preview_selected_btn,
            self.open_file_location_btn,
            self.recovered_only_checkbox,
        ):
            widget.configure(state=state)
        for row in self.results_list.winfo_children():
            for widget in row.winfo_children():
                if isinstance(widget, (ctk.CTkCheckBox, ctk.CTkButton)):
                    widget.configure(state=state)
        if enabled:
            self.show_page("results")
        else:
            for button in self.nav_buttons.values():
                button.configure(state="disabled")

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
        if self.scanning:
            self.cancel_scan()
            return
        if self.saving:
            return
        self.show_page("home")


def main() -> None:
    app = OpenRescueApp()
    app.mainloop()


if __name__ == "__main__":
    main()
