# OpenRescue Initial Audit

## Original project assessment

The original `openrescue.py` is a prototype GUI. It has no real recovery engine:

- `run_scan` simulated work with `time.sleep`.
- It created fake files containing `Dummy recovered data...`.
- It never opened or read the source drive.
- It accepted an output folder but did not keep source and destination conflicts from being selected.
- It used Tkinter widgets from a background thread.
- It did not support cancellation safely or report interrupted operations.
- The attached `real drrive demo.py` was only a read/snippet example and was not integrated.
- The project initially had no tests or dependency manifest.

## Corrected in this pass

| Area | Status |
|---|---|
| Real streaming signature scanning | Implemented |
| Fake scan and fake files | Removed |
| Cross-chunk signature overlap | Implemented |
| Duplicate filename protection | Implemented |
| Source/destination volume check | Implemented |
| Thread-safe UI updates | Implemented |
| Cancellation | Implemented |
| Unit tests for signatures and output safety | Implemented |
| Desktop icon and documented developer workflows | Implemented |
| Cross-platform core test automation | Windows and Ubuntu passed; macOS runner queued |
| Installer and signed distribution | Not implemented |

## Remaining limitations

- Raw physical devices are not supported; separate platform adapters and permission flows are required.
- Signature carving is not filesystem-aware.
- File timestamps and original names cannot be recovered from carved data alone.
- ZIP-based Office formats are not distinguished by signature alone.
- No filesystem metadata recovery is implemented for NTFS, FAT32, exFAT, APFS, HFS+, or ext4.
- macOS and Linux hardware scans are not fully verified in this environment.

## Verification run

- `python -m compileall -q .`: passed.
- `python -m pytest -q`: 5 tests passed on the current Windows development environment.
- Editable package install from `pyproject.toml`: passed on Windows; entry point and icon resource were found.
- Python wheel build: passed on Windows; the built wheel includes the app entry point and icon.
- GitHub Actions on commit `26082b2`: Windows and Ubuntu jobs passed; macOS job was queued when this audit was updated.
- Synthetic tests cover signature category filtering, cross-chunk JPG footer detection, source immutability, non-overwrite behavior, and destination checks.

## Feature status

- Real streaming carving: **IMPLEMENTED AND VERIFIED** for synthetic file fixtures.
- Data-safety destination checks: **IMPLEMENTED AND VERIFIED** for same-volume fixture paths.
- GUI workflow: **IMPLEMENTED BUT NOT FULLY VERIFIED** on cross-platform desktops.
- Physical disk discovery: **NOT IMPLEMENTED**; a file or image can be selected.
- NTFS/FAT32/exFAT/APFS/HFS+/ext4 metadata recovery: **NOT IMPLEMENTED**.
- macOS/Linux/Windows hardware scan verification: **BLOCKED BY PLATFORM OR HARDWARE LIMITATIONS**.
- CI checks on Windows/macOS/Linux: **IMPLEMENTED BUT NOT FULLY VERIFIED**; Windows and Ubuntu pass, macOS result is pending.
