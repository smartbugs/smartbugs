#!/usr/bin/env python3
"""Unit tests for tests/integration/reparse_check.py (no Docker, no SmartBugs): two small result trees are built
in temp folders and compared. Run: python3 tests/integration/test_reparse_check.py"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "reparse_check.py")
spec = importlib.util.spec_from_file_location("reparse_check", SCRIPT)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

TESTS = []
TASK = os.path.join("r", "A.sol")


def test(f):
    TESTS.append(f)
    return f


def rule(name):
    return {"id": "solast_0_2_0_" + name.replace("-", "_"), "name": name}


def sarif(level="error", rules=("classic-reentrancy", "integer-overflow")):
    return {"version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "SolAST", "rules": [rule(n) for n in rules]}},
        "results": [{"ruleId": rule("classic-reentrancy")["id"], "level": level,
                     "locations": [{"physicalLocation": {"region": {"startLine": 2, "startColumn": 32}}}]}]}]}


def result(errors=()):
    return {"findings": [{"name": "classic-reentrancy", "line": 2, "column": 32}], "errors": list(errors),
            "fails": [], "infos": []}


def write(root, name, doc):
    with open(os.path.join(root, TASK, name), "w") as f:
        json.dump(doc, f)


def tree(errors=()):
    """-> (original, reparsed): two trees with the same task folder r/A.sol (smartbugs.json, result.json, result.sarif)"""
    roots = []
    for _ in range(2):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, TASK))
        write(root, "smartbugs.json", {"filename": "A.sol"})
        write(root, "result.json", result(errors))
        write(root, "result.sarif", sarif())
        roots.append(root)
    return roots


def done(*roots):
    for r in roots:
        shutil.rmtree(r)


@test
def identical_trees_pass():
    a, b = tree()
    assert R.compare(a, b) == (1, []), R.compare(a, b)
    done(a, b)


@test
def rule_order_alone_is_not_a_difference():
    # SmartBugs builds the rule list from a set: its order changes between processes, the results do not
    a, b = tree()
    write(b, "result.sarif", sarif(rules=("integer-overflow", "classic-reentrancy")))
    assert R.compare(a, b) == (1, []), R.compare(a, b)
    done(a, b)


@test
def changed_result_json_is_a_difference():
    a, b = tree()
    with open(os.path.join(b, TASK, "result.json"), "a") as f:
        f.write("\n")   # one byte: result.json is compared as bytes
    n, problems = R.compare(a, b)
    assert n == 1 and len(problems) == 1 and TASK in problems[0] and "result.json" in problems[0], problems
    done(a, b)


@test
def changed_sarif_result_is_a_difference():
    a, b = tree()
    write(b, "result.sarif", sarif(level="note"))
    n, problems = R.compare(a, b)
    assert n == 1 and len(problems) == 1 and "result.sarif" in problems[0], problems
    done(a, b)


@test
def missing_reparsed_file_is_a_difference():
    a, b = tree()
    os.remove(os.path.join(b, TASK, "result.sarif"))
    n, problems = R.compare(a, b)
    assert n == 1 and len(problems) == 1 and "result.sarif" in problems[0], problems
    done(a, b)


@test
def missing_reparsed_folder_is_a_difference():
    a, b = tree()
    shutil.rmtree(os.path.join(b, TASK))
    n, problems = R.compare(a, b)
    assert n == 1 and len(problems) == 1 and TASK in problems[0], problems
    done(a, b)


@test
def folder_with_errors_is_compared_too():
    # a result with errors (parse error, timeout) is reparsed and compared like any other
    a, b = tree(errors=["SolAST could not parse the file"])
    assert R.compare(a, b) == (1, [])
    write(b, "result.json", result(errors=["something else"]))
    n, problems = R.compare(a, b)
    assert n == 1 and len(problems) == 1 and "result.json" in problems[0], problems
    done(a, b)


@test
def unreadable_sarif_is_a_difference():
    a, b = tree()
    for root in (a, b):   # the same bytes on both sides: not JSON is still not a comparable SARIF
        with open(os.path.join(root, TASK, "result.sarif"), "w") as f:
            f.write("{")
    n, problems = R.compare(a, b)
    assert n == 1 and len(problems) == 1 and "result.sarif" in problems[0], problems
    done(a, b)


@test
def empty_tree_fails():
    a, b = tempfile.mkdtemp(), tempfile.mkdtemp()
    assert R.compare(a, b) == (0, [])
    p = subprocess.run([sys.executable, SCRIPT, a, b], capture_output=True, text=True)
    assert p.returncode == 1 and "reparse: 0 task folders" in p.stdout, (p.returncode, p.stdout)
    done(a, b)


@test
def command_line_reports_and_exits():
    a, b = tree()
    p = subprocess.run([sys.executable, SCRIPT, a, b], capture_output=True, text=True)
    assert p.returncode == 0 and p.stdout.splitlines()[0] == "reparse: 1 task folders, 0 differ", p.stdout
    write(b, "result.sarif", sarif(level="note"))
    p = subprocess.run([sys.executable, SCRIPT, a, b], capture_output=True, text=True)
    lines = p.stdout.splitlines()
    assert p.returncode == 1 and lines[0] == "reparse: 1 task folders, 1 differ" and "result.sarif" in lines[1], p.stdout
    done(a, b)


def main():
    failed = 0
    for t in TESTS:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {t.__name__}: {type(exc).__name__}: {exc}")
    print(f"{len(TESTS) - failed}/{len(TESTS)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
