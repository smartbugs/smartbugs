#!/usr/bin/env python3
"""Reparse round-trip: SmartBugs' reparse must rebuild every archived result identically.

SmartBugs archives the container log (result.log) and the tar of /output/ (result.tar) of every
task. This check copies a results folder, deletes every result.json and result.sarif in the
copy, runs SmartBugs' reparse (--sarif) on it with the installed tool folders, and compares the
rebuilt files with the originals (result.json as it is, result.sarif up to the order of its rule
list, see load()). A difference means the parser no longer reads its own
archived output the same way (or the original result did not come from this parser).

Usage (SmartBugs' Python; in the integration repository the tool folders are installed first):
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file> [results dir]
Default results dir: results/ next to this file (written by run_tests.sh).
Exit code 1 on any difference.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import sb.cfg

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
REBUILT = (sb.cfg.PARSER_OUTPUT, sb.cfg.SARIF_OUTPUT)   # result.json, result.sarif


def load(path):
    """Parsed JSON, or None. In SARIF files the rule list of each run is sorted by id: SmartBugs
    builds it from a Python set of finding names (sb/sarif.py), so its order changes from one
    process to the next, while the rules themselves and the results (which refer to rules by id)
    stay the same."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if path.endswith(sb.cfg.SARIF_OUTPUT):
        for run in data.get("runs", []):
            rules = run.get("tool", {}).get("driver", {}).get("rules")
            if isinstance(rules, list):
                rules.sort(key=lambda rule: rule.get("id", ""))
    return data


def main():
    results = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "results"))
    sb_home = str(sb.cfg.SB_HOME)
    install = os.path.join(REPO, "smartbugs-tool", "install.sh")
    if os.path.isfile(install):   # only in the integration repository
        subprocess.run([install, sb_home], check=True, stdout=subprocess.DEVNULL)

    folders = sorted(os.path.relpath(path, results) for path, _, files in os.walk(results) if sb.cfg.TASK_LOG in files)
    if not folders:
        print(f"reparse: no results in {results}")
        sys.exit(1)

    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "results")
        shutil.copytree(results, copy)
        for d in folders:
            for name in REBUILT:
                if os.path.exists(os.path.join(copy, d, name)):
                    os.remove(os.path.join(copy, d, name))
        # the module, not the ./reparse launcher: the launcher splits paths that contain spaces
        subprocess.run([sys.executable, "-m", "sb.reparse", "--sarif", "--processes", "4", copy],
                       check=True, cwd=sb_home, env=dict(os.environ, PYTHONPATH=sb_home))
        for d in folders:
            for name in REBUILT:
                original, rebuilt = load(os.path.join(results, d, name)), load(os.path.join(copy, d, name))
                if original is None:
                    problems.append(f"{d}: no readable {name} in the archived result")
                elif rebuilt is None:
                    problems.append(f"{d}: reparse wrote no {name}")
                elif original != rebuilt:
                    problems.append(f"{d}: {name} differs after reparse")

    for p in problems:
        print(f"reparse: {p}")
    print(f"reparse: {len(folders)} results, {len(folders) - len({p.split(':')[0] for p in problems})} identical"
          if problems else f"reparse: {len(folders)} results identical")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
