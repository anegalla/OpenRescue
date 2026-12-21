from __future__ import annotations

import os
from pathlib import Path


def physical_volume_key(path: str) -> str:
    absolute = os.path.abspath(path)
    if os.name == "nt":
        drive = os.path.splitdrive(absolute)[0].lower()
        return drive or os.path.realpath(absolute).lower()
    try:
        return f"unix-device:{os.stat(absolute).st_dev}"
    except OSError:
        return str(Path(absolute).anchor or "/")


def validate_source_destination(source: str, destination: str) -> None:
    source_key = physical_volume_key(source)
    destination_key = physical_volume_key(destination)
    if source_key == destination_key:
        raise ValueError("The recovery destination must be on a different physical drive or volume.")
