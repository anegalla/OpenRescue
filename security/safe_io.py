from __future__ import annotations

import os
from pathlib import Path

from recovery.windows_volume import (
    is_windows_volume_device_path,
    windows_disk_numbers_for_path,
)


def physical_volume_key(path: str) -> str:
    if is_windows_volume_device_path(path):
        return path[4:6].lower()
    absolute = os.path.abspath(path)
    if os.name == "nt":
        drive = os.path.splitdrive(absolute)[0].lower()
        return drive or os.path.realpath(absolute).lower()
    try:
        return f"unix-device:{os.stat(absolute).st_dev}"
    except OSError:
        return str(Path(absolute).anchor or "/")


def validate_source_destination(source: str, destination: str) -> None:
    if is_windows_volume_device_path(source):
        source_disks = windows_disk_numbers_for_path(source)
        destination_disks = windows_disk_numbers_for_path(destination)
        if not source_disks or not destination_disks:
            raise ValueError(
                "OpenRescue could not verify the physical drive for the source or destination."
            )
        if source_disks.intersection(destination_disks):
            raise ValueError(
                "The recovery destination must be on a different physical drive from the scanned volume."
            )
        return

    source_key = physical_volume_key(source)
    destination_key = physical_volume_key(destination)
    if source_key == destination_key:
        raise ValueError("The recovery destination must be on a different physical drive or volume.")
