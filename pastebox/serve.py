from __future__ import annotations

from waitress import serve

from . import create_app


def main() -> None:
    app = create_app()
    serve(
        app,
        host=app.config["HOST"],
        port=app.config["PORT"],
        threads=8,
        channel_timeout=600,
        url_scheme="http",
    )


if __name__ == "__main__":
    main()

