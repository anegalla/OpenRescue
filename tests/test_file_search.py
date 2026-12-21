from pathlib import Path

import pytest

from recovery.file_search import ExistingFileScanner
from recovery.models import ScanCancelled


def test_existing_file_search_finds_matching_extensions_recursively(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    photo = nested / "family.JPG"
    photo.write_bytes(b"existing photo bytes")
    (nested / "notes.txt").write_text("existing document", encoding="utf-8")

    scanner = ExistingFileScanner()
    results = list(scanner.scan((tmp_path,), "Photos"))

    assert [(item.name, item.extension, item.size) for item in results] == [
        ("family.JPG", "jpg", len(b"existing photo bytes"))
    ]
    assert photo.read_bytes() == b"existing photo bytes"
    assert scanner.files_found == 1


def test_existing_file_search_does_not_find_deleted_or_other_category_files(tmp_path: Path) -> None:
    (tmp_path / "already-here.txt").write_text("text", encoding="utf-8")
    scanner = ExistingFileScanner()

    assert list(scanner.scan((tmp_path,), "Photos")) == []


def test_existing_file_search_rejects_unknown_category(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unknown file category"):
        list(ExistingFileScanner().scan((tmp_path,), "Unknown"))


def test_existing_file_search_observes_cancellation(tmp_path: Path) -> None:
    scanner = ExistingFileScanner()
    scanner.cancel()

    with pytest.raises(ScanCancelled):
        list(scanner.scan((tmp_path,), "Everything"))
