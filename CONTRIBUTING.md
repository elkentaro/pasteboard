# Contributing

PasteBox is maintained as a small self-hosted Flask application. Keep changes focused, testable, and easy to operate on a private network.

## Local Development

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/pytest
```

For a runnable local instance, create `pastebox.cfg` first:

```bash
./setup.sh
.venv/bin/python -m pastebox.serve
```

## Pull Requests

- Explain the behavior change and why it is needed.
- Add or update tests for user-visible behavior, storage behavior, security checks, or maintenance commands.
- Avoid committing local runtime files such as `pastebox.cfg`, `.venv/`, `data/`, caches, or generated archives.
- Keep vendored browser assets under `pastebox/static/vendor/` with license files.

## Release Checklist

1. Update `CHANGELOG.md`.
2. Run `.venv/bin/pytest`.
3. Confirm `pastebox.cfg.example` still documents all required settings.
4. Tag the release, for example `git tag v0.1.0 && git push origin v0.1.0`.
