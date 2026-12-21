from __future__ import annotations

from pathlib import Path
from typing import BinaryIO

from recovery.windows_volume import WindowsVolumeReader, is_windows_volume_device_path


def open_recovery_source(source: str) -> BinaryIO | WindowsVolumeReader:
    if is_windows_volume_device_path(source):
        return WindowsVolumeReader(source)
    return Path(source).open("rb", buffering=0)
