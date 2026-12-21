# Developer guide

## Requirements

- Python 3.10 or newer
- Tk support for the selected Python installation to launch the GUI
- Internet access for the initial pip install only

## Setup

```bash
python -m venv .venv
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe openrescue.py
```

macOS/Linux:

```bash
./.venv/bin/python -m pip install -r requirements-dev.txt
./.venv/bin/python -m pytest -q
./.venv/bin/python openrescue.py
```

## Tests and fixtures

Tests belong under `tests/` and should use temporary synthetic data. Never open raw block devices from automated tests. Keep fixtures small and include expected byte ranges or hashes when testing candidate output.

The GitHub Actions matrix checks the core tests and Python compilation on Ubuntu, Windows, and macOS. It does not launch a graphical desktop, test physical disks, certify file-format validity, or test real deleted files.

## Architecture

- `openrescue.py`: desktop workflow and presentation.
- `recovery/signatures.py`: signature-pattern definitions and category filtering.
- `recovery/carving.py`: buffered scan and selected-candidate output.
- `recovery/result_store.py`: temporary paginated results and candidate selection state.
- `security/safe_io.py`: detected volume comparison.
- `tests/`: non-destructive tests.

Current code is intentionally not a complete recovery architecture. Before adding device access, design platform-specific read-only adapters, source identity checks, mount/device safety, interruption handling, and realistic disposable-image integration tests.

## Releases

There are currently no installer or executable build configurations. Do not upload binaries as releases until clean-machine installation, signing requirements, GPL source correspondence, and platform-specific permission behavior have been verified.
