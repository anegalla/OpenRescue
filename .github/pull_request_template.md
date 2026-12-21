## Summary

Describe the change and its user-visible effect.

## Safety and recovery impact

- [ ] Does not write to or alter a scan source.
- [ ] Uses synthetic fixtures or disposable images for tests.
- [ ] Documents limitations and uncertainty honestly.
- [ ] Does not execute recovered files.

## Verification

- [ ] `python -m pytest -q`
- [ ] `python -m compileall -q .`
- [ ] Manual checks performed (describe platform and steps):
