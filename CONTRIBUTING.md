# Contributing

Thanks for helping improve OpenRescue. The project is experimental, so accuracy and protecting source data matter more than adding features quickly.

## Before starting

- Read [the limitations guide](docs/LIMITATIONS.md) and [security policy](SECURITY.md).
- Search existing issues and pull requests before opening a new one.
- For larger changes, open an issue first to agree on scope.
- Never share actual disk images, recovered files, credentials, or identifying file paths.

## Development setup

Use Python 3.10+ and follow the setup in [the developer guide](docs/DEVELOPMENT.md). Run tests using synthetic fixtures only:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m compileall -q .
```

## Pull requests

- Keep changes focused and explain safety implications.
- Add tests for changed behavior; do not test against physical drives.
- Describe exactly which platforms and commands you verified.
- Do not claim filesystem or format support without reproducible tests.
- Keep error paths visible; do not silently substitute simulated results.

## Code of conduct

Be respectful, patient, and constructive. Do not post personal data or blame people for data loss.
