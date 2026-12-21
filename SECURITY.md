# Security policy

## Scope and warning

OpenRescue is an early alpha. It processes untrusted bytes from user-selected files and is not certified for forensic or production recovery. Do not use it as the sole recovery method for valuable data.

## Reporting a vulnerability

Please use GitHub's **Report a vulnerability** option on the repository Security page for private disclosure when available. If private reporting is unavailable, contact the repository owner through their GitHub profile and request a private channel. Do not include disk images, recovered content, secrets, or personal data in a public issue.

Include a concise description, affected revision, reproduction steps using a synthetic fixture, and potential impact. Allow maintainers reasonable time to investigate before public disclosure.

## Security practices

- Never run recovered files.
- Never test against a real user's drive.
- Keep source images read-only and use disposable fixtures.
- Report dependency or path-handling issues privately.
- OpenRescue does not need network access during scanning; report unexpected network behavior.
