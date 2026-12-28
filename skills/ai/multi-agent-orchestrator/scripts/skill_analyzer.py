"""Aggregate anonymous events; recurrence is not proof of a skill gap."""
import argparse
import json
from pathlib import Path
from experience_log import STATES, LEVELS, identifier


def summarize(lines):
    groups = {}
    for number, line in enumerate(lines, 1):
        try:
            row = json.loads(line)
            cause, task = identifier(row["cause"]), identifier(row["task"])
            if row["state"] not in STATES or row["evidence"] not in LEVELS:
                raise ValueError("invalid category")
        except (KeyError, TypeError, ValueError, argparse.ArgumentTypeError):
            raise ValueError(f"invalid event at line {number}") from None
        tasks, verified = groups.setdefault(cause, (set(), set()))
        tasks.add(task)
        if row["state"] == "success" and row["evidence"] == "A":
            verified.add(task)
    return {key: dict(tasks=len(all_tasks), repeated=len(all_tasks) >= 2,
                      measured_success_tasks=len(successes))
            for key, (all_tasks, successes) in sorted(groups.items())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    with parser.parse_args().file.open(encoding="utf-8") as stream:
        print(json.dumps(summarize(stream), indent=2))
