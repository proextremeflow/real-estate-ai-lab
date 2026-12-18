"""Start the web app: python -m real_estate_ai.platform [--host 127.0.0.1] [--port 8000] [--db data/platform.sqlite3]"""
import argparse
import os

import uvicorn

from .api import create_app


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m real_estate_ai.platform")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--db", default=os.environ.get("REAI_DB", "data/platform.sqlite3"))
    p.add_argument("--dev", action="store_true", help="allow session cookies over plain http (localhost only)")
    a = p.parse_args()
    os.makedirs(os.path.dirname(a.db) or ".", exist_ok=True)
    uvicorn.run(create_app(a.db, secure_cookies=not a.dev), host=a.host, port=a.port)


if __name__ == "__main__":
    main()
