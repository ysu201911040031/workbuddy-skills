"""Append one approved, non-sensitive event to a user-selected JSONL file."""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

STATES = ("success", "failed", "retry", "blocked", "partial", "corrected", "missed", "rework")
LEVELS = ("A", "B", "C", "D")


def identifier(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value):
        raise argparse.ArgumentTypeError("use a short anonymous lowercase id")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("task", type=identifier)
    parser.add_argument("cause", type=identifier)
    parser.add_argument("state", choices=STATES)
    parser.add_argument("evidence", choices=LEVELS)
    args = parser.parse_args()
    if args.file.suffix != ".jsonl" or args.file.is_symlink():
        parser.error("select a non-symlink .jsonl path")
    event = dict(task=args.task, cause=args.cause, state=args.state,
                 evidence=args.evidence, at=datetime.now(timezone.utc).isoformat())
    with args.file.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")


if __name__ == "__main__":
    main()
