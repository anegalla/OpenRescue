from pathlib import Path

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
    source.write_bytes(b"x" * 7 + b"\xff\xd8\xffJPEG-DATA\xff\xd9" + b"y" * 20)
    engine = RecoveryEngine(chunk_size=16, overlap_size=8)
    results = list(engine.scan(str(source), str(output), "Photos"))
    jpg_results = [item for item in results if item["extension"] == "jpg"]
    assert len(jpg_results) == 1
    assert (output / "jpg" / jpg_results[0]["name"]).read_bytes() == b"\xff\xd8\xffJPEG-DATA\xff\xd9"
