"""Compare paired observed pass/fail and routing results. No agent is invoked."""
import argparse
import json
from pathlib import Path


def compare(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("need paired results")
    seen = set()
    counts = {k: 0 for k in ("before_pass", "after_pass", "false_positive", "miss", "regression")}
    for row in rows:
        case = row["id"]
        if not isinstance(case, str) or not case.strip() or case in seen:
            raise ValueError("missing or duplicate case id")
        seen.add(case)
        keys = ("before", "after", "expected_trigger", "actual_trigger")
        if not all(type(row[k]) is bool for k in keys):
            raise ValueError("all observations must be booleans")
        before, after, expected, actual = (row[k] for k in keys)
        counts["before_pass"] += before
        counts["after_pass"] += after
        counts["false_positive"] += actual and not expected
        counts["miss"] += expected and not actual
        counts["regression"] += before and not after
    return dict(cases=len(seen), **counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    print(json.dumps(compare(json.loads(parser.parse_args().file.read_text(encoding="utf-8")))))
