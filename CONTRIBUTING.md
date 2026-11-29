# Contributing

Thanks for helping improve ANTIK Remote.

## Setup

You need macOS 12 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/). `uv` installs Python 3.12 if needed.

```sh
uv sync --locked --group dev
```

## Checks

Run both before opening a pull request:

```sh
uv run ruff check .
uv run pytest -q
```

Continuous integration runs the same checks on macOS (Intel and Apple Silicon).

## Guidelines

- **Keep the `/v1` API backwards compatible.** Changes must be additive: new endpoints and new optional or response fields. Do not rename, remove or change the meaning of existing fields or endpoints.
- **Keep old commands working.** Existing entry points and the compatibility shims (`antik_api.py`, `antik_mcp.py`, `refresh_channels.py`, `antik_voice/`) must keep running.
- **Support macOS 12 on Intel.** Do not add dependencies that have no wheel or build path for macOS 12 on x86_64. Check the lock file with the 2015 iMac 5K in mind.
- **Tests must not need hardware or the network.** No microphone, browser, display or internet access in the default test run. Tests that do need them must be marked with `@pytest.mark.hardware`; the default run excludes them.
- **Keep changes focused.** Describe the user-visible effect in the pull request and update `CHANGELOG.md` under "Unreleased" when behavior changes.
- **Do not commit secrets or personal data.** Never commit tokens, browser profiles, `.antik-remote/` contents or machine-specific host names and paths.

## Reporting bugs and security issues

Use the bug report form for ordinary bugs and include the output of `uv run antik-doctor`. For security issues, follow [SECURITY.md](SECURITY.md) and do not open a public issue.
