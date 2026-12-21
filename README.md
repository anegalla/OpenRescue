# OpenRescue

[![Tests](https://github.com/anegalla/OpenRescue/actions/workflows/tests.yml/badge.svg)](https://github.com/anegalla/OpenRescue/actions/workflows/tests.yml)

OpenRescue is a free, offline-first data recovery experiment built with Python and CustomTkinter. Its goal is to make recovery approachable without ads, subscriptions, accounts, or cloud uploads.

> **Early alpha — not production recovery software.** Recovery is heuristic signature carving over a disk-image file, or over a selected mounted Windows volume opened read-only. It has not been validated against real-world deleted data or physical drives. Do not rely on it as the only copy of a recovery attempt. When data is valuable, stop using the affected device and consult a qualified recovery professional.

## What currently works

- Scans a user-selected disk-image file, or a mounted Windows drive-letter volume, read-only and lets you filter, browse, and select candidate byte ranges.
- Writes only selected candidates after review, into file-type subfolders under a destination you choose; the saved path is shown and can be opened from the result details.
- Scans in buffered chunks instead of reading the complete source into memory.
- Offers a separate filename-extension search for files that still exist in a selected folder/drive or across detected drives.
- Keeps the complete result list in a temporary local database; existing-file search stores paths and sizes only and never copies or reads file contents.
- Lets the user cancel either scan.
- Avoids overwriting existing result filenames and verifies the source bytes before saving a selected candidate.
- Rejects a recovery destination on the same physical disk as a selected Windows volume; disk-image recovery rejects a destination on the same volume.
- Previews supported images, PDF pages, Office/text content, and audio/video in-app; plays media audio when available.
- Runs synthetic core tests on Windows, macOS, and Linux in GitHub Actions.

The two scan modes are intentionally distinct: **deleted-file recovery** scans a disk image or a selected Windows drive-letter volume for possible deleted-file content; **existing-file search** lists present files by extension and cannot recover deleted files. Windows drive recovery is raw-volume signature carving, not filesystem-aware recovery, and requires sufficient permissions (usually running as administrator). There is no whole-device scan for unmounted disks or universal “recover everything” mode.

Scans do not save candidates automatically. Browse and filter the paginated results, select candidates, and choose **Save selected files** to choose a destination on a different physical drive. The recovered-only checkbox shows saved files; turn it off to see all candidates. Files are saved under `<destination>\<type>\recovered_00001.<ext>` (using the platform's path separators); the completion message gives the destination, and **Open file location** opens a saved result's containing folder. Candidate files may be partial or invalid. Result metadata is stored locally in a temporary database while the app runs; the database contains paths and scan metadata, not existing-file contents.

The scanner recognizes a collection of header/marker patterns for image, video, document, archive, audio, database, and executable formats. A recognized pattern is only a **candidate**: the output may be incomplete, mislabeled, corrupted, or unopenable. Some formats share signatures and cannot be distinguished without parsing their complete container structures.

Select a result to inspect its location and metadata in the details pane, then choose **Preview** to inspect supported content without changing the source. Existing-file results show their current path. Carved candidates show the disk-image or drive source and byte offset; signature carving cannot reconstruct a deleted file's original name or folder. Incomplete candidates may fail to preview or play. Preview parsers and media decoders process untrusted file data inside the app and are not sandboxed; never execute recovered files.

## Safety first

1. Stop using the affected device immediately. New writes can overwrite deleted data.
2. Do not install OpenRescue or save results onto the affected device.
3. Use a disk image where possible. Windows drive recovery reads only mounted drive-letter volumes, requires raw-device permission, and has not been validated against failing or unusual hardware.
4. Choose a destination on a separate physical device. For Windows volume scans the app compares physical disk extents and blocks a destination on the same disk. For disk-image scans the safety check compares volumes; separate partitions on one physical disk may still be unsafe.
5. Never execute recovered files. Treat all recovered data as untrusted.

OpenRescue does not format, repair, initialize, or intentionally write to the source. It does not send scan data to a server. This is not a guarantee of successful recovery or protection against hardware failure.

## Platform and filesystem status

| Area | Status |
|---|---|
| Windows 10/11 | Disk-image scans and core tests run in CI; selected mounted drive-letter volumes can be scanned read-only with sufficient permissions, but real-drive recovery is not validated |
| macOS | Core tests run in CI; GUI and physical-drive behavior are not verified |
| Linux | Core tests run in CI; GUI and physical-drive behavior are not verified |
| NTFS, FAT32, exFAT, APFS, HFS+, ext4 | No filesystem metadata recovery implemented |
| Unmounted physical disks/partitions | Not enumerated or opened; Windows recovery is limited to mounted fixed/removable drive letters |
| Existing file search | Selected folders/drives; all detected local drives can be searched |

On Windows, the all-drives search enumerates fixed and removable drive letters and skips network drives. On macOS/Linux it starts at the filesystem root and prunes common virtual/system paths; mounted volumes may also be traversed. Permission-restricted locations are counted as skipped. This is a filename-extension search only, not a deleted-file scan.

Preview support depends on the format and the integrity of the result. Images, PDF pages, common Office document text, RTF, plain text, and detected audio/video streams are supported. Office previews extract text only; they do not reproduce the original layout. Audio playback requires a working output device. On some Linux distributions, install the PortAudio runtime library (for example `libportaudio2` on Debian/Ubuntu) if audio playback reports that PortAudio is unavailable.

## File formats

The signature table includes patterns for JPEG, PNG, GIF, BMP, TIFF, WebP, HEIC, MP4, MOV, AVI, MKV, M4V, PDF, ZIP-based Office containers, RAR, 7z, GZIP, TAR, MP3, WAV, FLAC, AAC, OGG, M4A, SQLite, EXE, and a few text forms.

This list means only that the engine contains a pattern for that family. It is **not** a promise of complete, valid, or filesystem-aware recovery. Formats with weak, ambiguous, container-specific, or missing end markers are especially likely to be partial. For example, DOCX/XLSX/PPTX are ZIP containers and are not reliably distinguishable by their leading bytes alone. See [the limitations guide](docs/LIMITATIONS.md).

## Install and run

Python 3.10 or newer is recommended. A working Tk installation is also required by the desktop UI.

### Windows

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe openrescue.py
```

The editable install also adds an `openrescue` launcher to the virtual environment's `Scripts` directory.

### macOS

Install Python 3 and ensure its distribution includes Tk, then:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -e .
./.venv/bin/python openrescue.py
```

### Debian/Ubuntu

Install Tk support for the system Python if needed (`sudo apt install python3-tk python3-venv`), then:

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -e .
./.venv/bin/python openrescue.py
```

Dependency installation needs internet access. Once installed, the app itself has no network feature or account requirement.

In VS Code, after creating `.venv` and installing dependencies, run **Terminal → Run Task → OpenRescue: Run desktop app**.

## Run tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m compileall -q .
```

Tests use temporary synthetic files only; they do not scan physical disks. Passing tests do not establish recovery accuracy.

## Build a Python wheel

```bash
python -m pip wheel . --no-deps --wheel-dir dist
```

This builds a Python package, not a standalone installer. The wheel still requires a compatible Python installation and a working Tk environment.

## Repository map

```text
openrescue.py          CustomTkinter application
recovery/              Signature definitions and streaming candidate scanner
recovery/file_search.py Metadata-only extension search for existing files
recovery/result_store.py Temporary paginated result and selection store
security/              Source/destination volume guard
resources/             Application icon assets
tests/                 Synthetic unit tests
docs/                  User, developer, and limitation guides
AUDIT.md               Current audit and known gaps
```

## Contributing

Please read [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and the [developer guide](docs/DEVELOPMENT.md) before opening a change. Never test against real user drives. Use disposable synthetic fixtures or a disposable disk image.

## License and privacy

OpenRescue is distributed under the GNU General Public License, version 3. See [LICENSE](LICENSE). The app has no analytics, telemetry, account system, or cloud upload feature. It reads the selected source and writes candidate files to the destination the user chooses.

## Current release state

There are no signed installers or platform packages yet. The GitHub Actions workflow verifies core tests, not GUI behavior or recovery correctness. Read [AUDIT.md](AUDIT.md) and [docs/LIMITATIONS.md](docs/LIMITATIONS.md) before use.
