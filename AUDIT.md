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
| Review and select candidates before writing outputs | Implemented |
| Paginated/filterable result browsing without a fixed result cap | Implemented with temporary SQLite storage |
| Fake scan and fake files | Removed |
| Cross-chunk signature overlap | Implemented |
| Duplicate filename protection | Implemented |
| Source/destination volume check | Implemented |
| Thread-safe UI updates | Implemented |
| Cancellation | Implemented |
| Unit tests for signatures and output safety | Implemented |
| Separate search for files that still exist | Implemented |
| All-detected-drive metadata search | Implemented; platform roots still need wider real-device validation |
| Desktop icon and documented developer workflows | Implemented |
| Cross-platform core test automation | Windows and Ubuntu passed; macOS runner queued |
| Installer and signed distribution | Not implemented |

## Remaining limitations

- Raw physical devices are not supported for deleted-file carving; separate platform adapters and permission flows are required.
- Signature carving is not filesystem-aware.
- File timestamps and original names cannot be recovered from carved data alone.
- ZIP-based Office formats are not distinguished by signature alone.
- No filesystem metadata recovery is implemented for NTFS, FAT32, exFAT, APFS, HFS+, or ext4.
- macOS and Linux hardware scans are not fully verified in this environment.

## Verification run

- `.venv\Scripts\python.exe -m pytest -q`: 13 tests passed on the current Windows development environment.
- `.venv\Scripts\python.exe -m compileall -q openrescue.py recovery tests`: passed.
- `.venv\Scripts\python.exe -m pip check`: passed.
- `.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir dist`: passed; the wheel contains the app entry point and `recovery/result_store.py`.
- Pylance signature compatibility: all 6 discovered `RecoveryEngine.scan` call sites are compatible.
- GitHub Actions on commit `71da3dd`: Windows and Ubuntu jobs passed; macOS was queued at the last recorded check.
- The new Windows root-discovery helper returned `C:\\`, `D:\\`, `E:\\`, and `F:\\` in this environment.
- Earlier manual GUI inspection showed all-drives existing-file search displaying live folder/file/skipped-location counts without a fabricated percentage. The new selectable-results GUI was not manually exercised.
- Synthetic tests cover category filtering, cross-chunk carving, no writes during scan, selected-only output, source immutability and change detection, non-overwrite behavior, result pagination beyond 2,000 entries, selection persistence, wildcard filtering, and destination checks.

## Feature status

- Real streaming carving: **IMPLEMENTED AND VERIFIED** for synthetic file fixtures.
- Data-safety destination checks: **IMPLEMENTED AND VERIFIED** for same-volume fixture paths.
- Existing-file extension search: **IMPLEMENTED AND VERIFIED** against temporary recursive fixtures; it does not read/copy file content.
- Search all local drives: **IMPLEMENTED BUT NOT FULLY VERIFIED**; Windows local-root discovery returned `C:\`, `D:\`, `E:\`, and `F:\` in this environment.
- GUI workflow, including filterable/paginated results and selected-candidate saving: **IMPLEMENTED; CORE TESTS PASS; GUI INTERACTION NOT MANUALLY VERIFIED**.
- Physical disk discovery for deleted-data recovery: **NOT IMPLEMENTED**; disk-image files only.
- NTFS/FAT32/exFAT/APFS/HFS+/ext4 metadata recovery: **NOT IMPLEMENTED**.
- macOS/Linux/Windows hardware scan verification: **BLOCKED BY PLATFORM OR HARDWARE LIMITATIONS**.
- CI checks on Windows/macOS/Linux: **IMPLEMENTED BUT NOT FULLY VERIFIED**; Windows and Ubuntu pass, macOS result is pending.

## In-app preview update

- Result rows now open a read-only preview showing an existing file's current path or a carved candidate's source-image path and byte offset. Signature carving still cannot reconstruct original deleted names or folders.
- Synthetic preview coverage includes PNG, multi-page PDF page rendering, DOCX/XLSX/PPTX text extraction, plain text/HTML, carved-source hash validation, Office archive expansion limits, audio decoding to a fake output device, playback stop cleanup, and video frame decoding.
- Preview parsers and media decoders process untrusted files in-process and are not sandboxed. Real hardware audio output and the desktop preview dialogs have not been manually exercised.
- Current local validation: `python -m pytest -q` passes 18 tests; `python -m compileall -q recovery openrescue.py tests`, `pip check`, and a wheel build pass. Python 3.10 binary dependency resolution was dry-run on Windows x64, Linux x64, and macOS ARM64; Python 3.10 runtime tests were not run.
