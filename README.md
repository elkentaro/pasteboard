# PasteBox

PasteBox is a self-hosted Flask application for sharing plain text and image galleries on a trusted local network. It stores paste metadata in SQLite, keeps uploaded payloads on disk, and includes optional browser-side encryption for individual pastes.

PasteBox is designed for direct local-network use. It does not require Docker, a CDN, analytics, a public database server, or external runtime services.

## Features

- Text-only, image-only, or combined pastes
- Up to 10 JPEG, PNG, or GIF files per paste by default
- 30 MB default per-image limit
- 40 MB default combined original-content limit
- 1 MB default text limit
- Immediate temporary uploads with progress and removal
- 24-hour cleanup for abandoned temporary uploads
- Optional per-paste browser encryption
- Public active index with thumbnails and short text previews
- Automatic archive after 30 days by default
- Searchable public archive metadata
- Admin restore, archive download, batch delete, and permanent delete
- Creator deletion links that hide content from public views
- Responsive interface for current Safari, Edge, Chrome, iOS, and Android

Encrypted paste keys are stored only in the URL fragment after `#` and are never sent to the server. Encrypted archive files remain encrypted. PasteBox intentionally defaults to plain HTTP for trusted local networks; do not expose it through router port forwarding.

## Requirements

- Python 3.11 or newer
- Linux if you want to use the provided systemd units
- A trusted private network
- Git for cloning and maintaining the repository

## Install

Clone the repository to the directory where you want to run PasteBox. `/opt/pastebox` is a common production location:

```bash
sudo mkdir -p /opt/pastebox
sudo chown "$USER":"$USER" /opt/pastebox
git clone git@github.com:YOUR_ACCOUNT/pastebox.git /opt/pastebox
cd /opt/pastebox
```

Install the Python environment:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -r requirements.txt
```

You can also use the Makefile:

```bash
make install
```

## Configure

PasteBox reads configuration from `pastebox.cfg`. Generate a local config with:

```bash
chmod +x setup.sh
./setup.sh
```

The setup script:

- Creates `.venv` if needed
- Installs runtime dependencies
- Prompts for the admin password
- Writes `pastebox.cfg` with file mode `0600`
- Creates `data/active`, `data/archive`, and `data/tmp`
- Generates machine-specific `systemd/*.generated` unit files

`pastebox.cfg` is ignored by git because it contains secrets. To configure manually instead, copy the example and replace the secret values:

```bash
cp pastebox.cfg.example pastebox.cfg
chmod 600 pastebox.cfg
```

Important settings:

| Setting | Purpose |
| --- | --- |
| `host` | Bind address. Use `0.0.0.0` for LAN access. |
| `port` | HTTP port. Default is `9911`. |
| `database` | SQLite database path. |
| `active_dir` | Current paste payload directory. |
| `archive_dir` | Archived paste ZIP directory. |
| `temp_dir` | Temporary upload directory. |
| `admin_username` | Admin login username. |
| `admin_password_hash` | Generated password hash for admin login. |
| `session_secret` | Flask session signing secret. |
| `max_images` | Maximum images per paste. |
| `max_image_mb` | Maximum upload size per image. |
| `max_paste_mb` | Maximum combined original content per paste. |
| `archive_after_days` | Age before active pastes are archived. |
| `lan_only` | Enables application-level private-network access checks. |
| `allowed_networks` | CIDR allowlist when `lan_only = true`. |

Relative paths in `pastebox.cfg` resolve from the repository root.

## Run

For a foreground process:

```bash
PASTEBOX_CONFIG=pastebox.cfg .venv/bin/python -m pastebox.serve
```

Or:

```bash
make run
```

Open:

```text
http://SERVER_LAN_IP:9911
```

Replace `SERVER_LAN_IP` with the private IP address of the host running PasteBox.

## Run With Systemd

Run `./setup.sh` first so local systemd unit files are generated with the correct user, group, paths, and config file.

Review the generated files:

```bash
sed -n '1,160p' systemd/pastebox.service.generated
sed -n '1,160p' systemd/pastebox-archive.service.generated
sed -n '1,160p' systemd/pastebox-archive.timer.generated
```

Install and start the units:

```bash
sudo cp systemd/pastebox.service.generated /etc/systemd/system/pastebox.service
sudo cp systemd/pastebox-archive.service.generated /etc/systemd/system/pastebox-archive.service
sudo cp systemd/pastebox-archive.timer.generated /etc/systemd/system/pastebox-archive.timer
sudo systemctl daemon-reload
sudo systemctl enable --now pastebox.service
sudo systemctl enable --now pastebox-archive.timer
```

Check status and logs:

```bash
systemctl status pastebox.service
systemctl status pastebox-archive.timer
journalctl -u pastebox.service --since today
```

## Maintenance

Run cleanup and archive maintenance manually:

```bash
PASTEBOX_CONFIG=pastebox.cfg .venv/bin/python -m pastebox.cli maintain
```

Or:

```bash
make maintain
```

The systemd timer runs the same maintenance command daily.

## Data And Backups

Runtime data lives under `data/` by default:

```text
data/
├── active/       # Current paste payloads
├── archive/      # Archived ZIP file per paste
├── tmp/          # Incomplete image uploads
└── pastebox.db   # SQLite metadata and text
```

Back up the full `data/` directory. Do not commit it.

## Development

Install development dependencies:

```bash
make install-dev
```

Run tests:

```bash
make test
```

Useful pre-commit checks:

```bash
make test
git diff --check
git status --short
```

The package metadata in `pyproject.toml` exposes console scripts when installed:

```bash
python -m pip install .
pastebox
pastebox-maintain maintain
```

## Repository Hygiene

The repository intentionally ignores:

- `pastebox.cfg`
- `data/`
- `.venv/`
- Python caches
- Build output
- Generated systemd units

Use `CHANGELOG.md` for release notes, `SECURITY.md` for vulnerability handling, and `CONTRIBUTING.md` for contributor workflow. GitHub Actions runs tests on pushes and pull requests.
