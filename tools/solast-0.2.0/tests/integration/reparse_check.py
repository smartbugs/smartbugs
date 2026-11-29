#!/usr/bin/env python3
"""Compares SmartBugs results with a reparsed copy of them (./reparse --sarif on the copy).

Usage: reparse_check.py <original results> <reparsed copy>
  For every task folder (a folder with smartbugs.json) under <original>:
    result.json   must be byte-identical in the copy
    result.sarif  must be equal as JSON once runs[*].tool.driver.rules is sorted by id: SmartBugs builds the rule
                  list from a set, so its order changes between processes while the rules and results do not
  A file missing on either side, an unreadable SARIF and a task folder missing in the copy are differences.
Prints "reparse: N task folders, M differ" and one line per difference; exit code 1 if M > 0 or N == 0.
"""
import json
import os
import sys


def task_folders(root):
    return sorted(os.path.relpath(d, root) for d, _, files in os.walk(root) if "smartbugs.json" in files)


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def normalised_sarif(data):
    """parsed SARIF with every run's rule list sorted by id; None if it is not JSON of that shape"""
    try:
        doc = json.loads(data)
        for run in doc["runs"]:
            rules = run["tool"]["driver"].get("rules")
            if rules is not None:
                rules.sort(key=lambda r: r["id"])
        return doc
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def compare(original, reparsed):
    """-> (number of task folders under original, ["<relative folder>: <what>"])"""
    folders = task_folders(original)
    problems = []
    for rel in folders:
        if not os.path.isdir(os.path.join(reparsed, rel)):
            problems.append(f"{rel}: no such folder in the reparsed copy")
            continue
        for name in ("result.json", "result.sarif"):
            a, b = read(os.path.join(original, rel, name)), read(os.path.join(reparsed, rel, name))
            if a is None or b is None:
                side = "both" if a is None and b is None else "the original" if a is None else "the reparsed copy"
                problems.append(f"{rel}: {name} missing in {side}")
            elif name == "result.json":
                if a != b:
                    problems.append(f"{rel}: result.json differs after reparse")
            else:
                sa, sb = normalised_sarif(a), normalised_sarif(b)
                if sa is None or sb is None:
                    problems.append(f"{rel}: result.sarif is not a readable SARIF log")
                elif sa != sb:
                    problems.append(f"{rel}: result.sarif differs after reparse (beyond the order of the rule list)")
    return len(folders), problems


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    n, problems = compare(sys.argv[1], sys.argv[2])
    differ = len({p.split(": ", 1)[0] for p in problems})
    print(f"reparse: {n} task folders, {differ} differ")
    for p in problems:
        print(p)
    sys.exit(1 if problems or n == 0 else 0)


if __name__ == "__main__":
    main()
