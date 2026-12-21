# OpenRescue

OpenRescue is an open-source, offline data recovery application built with Python and CustomTkinter.

## Current status

OpenRescue currently supports read-only signature carving of a selected image or readable source file. It does not create fake recoveries and does not write to the source volume.

Supported in the implemented engine:

- JPG, PNG, GIF, BMP, TIFF, WebP, HEIC signatures
- MP4, MOV, AVI, MKV, 3GP, M4V signatures
- PDF, DOCX/XLSX/PPTX/ZIP signatures
- RAR, 7Z, GZIP, TAR signatures
- MP3, WAV, FLAC, AAC, OGG, M4A signatures
- SQLite, EXE and text signatures
- Streaming reads, cancellation, overlap across chunk boundaries and SHA-256 candidate hashes

## Important limitations

Signature carving cannot guarantee recovery. It does not restore fragmented files or original filenames and timestamps. The filesystem-aware recovery claims for NTFS, FAT32, exFAT, APFS, HFS+ and ext4 are not implemented or verified.

Stop using the affected drive before attempting recovery. Never save recovered files to the affected physical source.

## Run

```powershell
cd C:\Users\lenovo\OneDrive\Desktop\OpenRescue
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe openrescue.py
```

## Test

```powershell
& .\.venv\Scripts\python.exe -m pip install pytest
& .\.venv\Scripts\python.exe -m pytest -q
```

## Recovery workflow

1. Choose a file category.
2. Confirm the data-safety warning.
3. Select a disk image or readable source file.
4. Select a destination on a different drive.
5. Review candidate results and integrity information.

Physical raw-disk support depends on operating-system access and elevated permissions. This pass intentionally does not implement unrestricted or simulated device access.
