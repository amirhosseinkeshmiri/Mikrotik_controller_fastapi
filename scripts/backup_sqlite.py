#!/usr/bin/env python3
import argparse
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def verify(path: Path) -> None:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        result = db.execute("PRAGMA integrity_check").fetchone()
    if result != ("ok",):
        raise RuntimeError(f"integrity verification failed for {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a verified online SQLite backup")
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error(f"source does not exist: {args.source}")
    if args.destination.exists():
        parser.error(f"destination already exists: {args.destination}")
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.destination.with_name(f".{args.destination.name}.{os.getpid()}.tmp")
    try:
        verify(args.source)
        with (
            closing(sqlite3.connect(args.source)) as source,
            closing(sqlite3.connect(temporary)) as destination,
        ):
            source.backup(destination)
        verify(temporary)
        temporary.replace(args.destination)
        print(f"verified backup created: {args.destination}")
        return 0
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
