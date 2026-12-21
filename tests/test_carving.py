from pathlib import Path

import pytest

from recovery.carving import RecoveryEngine
from recovery.signatures import signatures_for


def test_signature_filters(tmp_path: Path) -> None:
    photos = signatures_for("Photos")
    assert photos
    assert all(item.category == "Photos" for item in photos)
    everything = signatures_for("Everything")
    assert len(everything) > len(photos)


def test_jpg_recovered_across_chunk_boundary(tmp_path: Path) -> None:
    source = tmp_path / "disk.bin"
    output = tmp_path / "output"
    original = b"x" * 7 + b"\xff\xd8\xffJPEG-DATA\xff\xd9" + b"y" * 20
    source.write_bytes(original)
    engine = RecoveryEngine(chunk_size=16, overlap_size=8)
    results = list(engine.scan(str(source), "Photos"))
    jpg_results = [item for item in results if item.extension == "jpg"]
    assert len(jpg_results) == 1
    assert jpg_results[0].confidence == "signature-bounded"
    assert not output.exists()
    saved = engine.save_candidate(jpg_results[0], str(output))
    assert saved.read_bytes() == b"\xff\xd8\xffJPEG-DATA\xff\xd9"
    assert source.read_bytes() == original


def test_saving_candidate_does_not_overwrite_existing_file(tmp_path: Path) -> None:
    source = tmp_path / "disk.bin"
    output = tmp_path / "output"
    source.write_bytes(b"\xff\xd8\xffFIRST\xff\xd9")

    engine = RecoveryEngine()
    candidate = next(engine.scan(str(source), "Photos"))
    first_result = output / "jpg" / candidate.name
    first_result.parent.mkdir(parents=True)
    first_result.write_bytes(b"keep this existing result")

    saved = engine.save_candidate(candidate, str(output))

    assert first_result.read_bytes() == b"keep this existing result"
    assert saved.name == "recovered_00001_1.jpg"
    assert saved.read_bytes() == b"\xff\xd8\xffFIRST\xff\xd9"


def test_scan_writes_only_the_candidate_the_user_selects(tmp_path: Path) -> None:
    source = tmp_path / "disk.bin"
    output = tmp_path / "output"
    first = b"\xff\xd8\xffFIRST\xff\xd9"
    second = b"\xff\xd8\xffSECOND\xff\xd9"
    source.write_bytes(b"prefix" + first + b"gap" + second)
    engine = RecoveryEngine()

    candidates = list(engine.scan(str(source), "Photos"))

    assert len(candidates) == 2
    assert not output.exists()
    saved = engine.save_candidate(candidates[0], str(output))

    assert saved.read_bytes() == first
    assert sorted(path.name for path in (output / "jpg").iterdir()) == [
        "recovered_00001.jpg"
    ]


def test_candidate_not_saved_if_source_changed_after_scan(tmp_path: Path) -> None:
    source = tmp_path / "disk.bin"
    output = tmp_path / "output"
    source.write_bytes(b"\xff\xd8\xffORIGINAL\xff\xd9")
    engine = RecoveryEngine()
    candidate = next(engine.scan(str(source), "Photos"))

    source.write_bytes(b"\xff\xd8\xffCHANGED!!\xff\xd9")

    with pytest.raises(OSError, match="changed after scanning"):
        engine.save_candidate(candidate, str(output))
    assert not (output / "jpg" / candidate.name).exists()
