from pathlib import Path

import pytest

from security.safe_io import validate_source_destination


def test_destination_cannot_be_source_directory(tmp_path: Path) -> None:
    source = tmp_path / "disk.img"
    source.write_bytes(b"data")
    with pytest.raises(ValueError):
        validate_source_destination(str(source), str(tmp_path))


def test_destination_subdirectory_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "disk.img"
    source.write_bytes(b"data")
    destination = tmp_path / "recovered"
    destination.mkdir()
    with pytest.raises(ValueError):
        validate_source_destination(str(source), str(destination))
