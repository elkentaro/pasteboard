from __future__ import annotations

import argparse

from . import create_app
from .services import archive_due_pastes, cleanup_temp_uploads


def main() -> None:
    parser = argparse.ArgumentParser(description="PasteBox maintenance commands")
    parser.add_argument("command", choices=["archive", "cleanup", "maintain"])
    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        archived = archive_due_pastes() if args.command in {"archive", "maintain"} else 0
        cleaned = cleanup_temp_uploads() if args.command in {"cleanup", "maintain"} else 0
    print(f"archived={archived} temporary_uploads_removed={cleaned}")


if __name__ == "__main__":
    main()

