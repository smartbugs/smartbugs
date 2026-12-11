#!/usr/bin/env python3
"""Tests for smartbugs-tool/solast-0.2.0/scripts/do_solidity.sh, run in the SolAST image (needs Docker).

Each case writes a .sol file, runs the wrapper as SmartBugs does (sh $BIN/do_solidity.sh <file> <timeout> $BIN)
and checks the protocol lines on stdout: SOLAST_IMPORTS <n> and SOLAST_EXIT <code>.
Usage: python3 tests/wrapper/test_wrapper.py [image]     (default smartbugs/solast:0.2.0)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
# the tool folder: smartbugs-tool/solast-0.2.0 in the integration repository, or tools/solast-0.2.0 itself when
# the tests live inside SmartBugs (tools/solast-0.2.0/tests/wrapper)
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "smartbugs-tool", "solast-0.2.0") if os.path.isdir(os.path.join(ROOT, "smartbugs-tool")) else ROOT
SCRIPTS = os.path.join(TOOL, "scripts")
IMAGE = sys.argv[1] if len(sys.argv) > 1 else "smartbugs/solast:0.2.0"

TESTS = []


def test(f):
    TESTS.append(f)
    return f


def run_wrapper_full(source, name="Case.sol", timeout=0):
    """Runs the wrapper as SmartBugs does -> dict: imports, exit, report (lines, sha256 from the SOLAST_REPORT
    line), out (stdout), bin_log ($BIN/log), ndjson (bytes of /output/findings.ndjson or None)"""
    work = tempfile.mkdtemp()
    shutil.copytree(SCRIPTS, os.path.join(work, "bin"))   # $BIN must be writable (the wrapper appends to $BIN/log)
    os.makedirs(os.path.join(work, "data"))
    os.makedirs(os.path.join(work, "output"))
    open(os.path.join(work, "data", name), "w", encoding="utf-8").write(source)
    cmd = ["docker", "run", "--rm", "--platform", "linux/amd64", "--network", "none",
           "-v", f"{work}/bin:/sb/bin", "-v", f"{work}/data:/sb/data:ro", "-v", f"{work}/output:/output", IMAGE,
           "sh", "/sb/bin/do_solidity.sh", f"/sb/data/{name}", str(timeout), "/sb/bin"]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    imports = re.search(r"^SOLAST_IMPORTS (\d+)$", out, re.M)
    code = re.search(r"^SOLAST_EXIT (\d+)$", out, re.M)
    report = re.search(r"^SOLAST_REPORT (\d+) ([0-9a-f]{64})$", out, re.M)
    log_path, nd_path = os.path.join(work, "bin", "log"), os.path.join(work, "output", "findings.ndjson")
    r = {"imports": int(imports[1]) if imports else None, "exit": int(code[1]) if code else None,
         "report": (int(report[1]), report[2]) if report else None, "out": out,
         "bin_log": open(log_path).read() if os.path.isfile(log_path) else "",
         "ndjson": open(nd_path, "rb").read() if os.path.isfile(nd_path) else None}
    shutil.rmtree(work)
    return r


def run_wrapper(source, name="Case.sol", timeout=0):
    """-> (imports, exit, stdout) of the wrapper on a file with this source"""
    r = run_wrapper_full(source, name, timeout)
    return r["imports"], r["exit"], r["out"]


def imports_of(source):
    imports, code, out = run_wrapper(source)
    assert code is not None, out
    return imports


@test
def no_import_is_zero():
    assert imports_of("pragma solidity ^0.8.0;\ncontract C {}\n") == 0


@test
def plain_import_counts():
    assert imports_of('pragma solidity ^0.8.0;\nimport "./Missing.sol";\ncontract C {}\n') == 1


@test
def inline_import_counts():
    assert imports_of('pragma solidity ^0.8.0; import "./Missing.sol"; contract C {}\n') == 1


@test
def single_quoted_import_without_space_counts():
    assert imports_of("pragma solidity ^0.8.0;\nimport'./Missing.sol';\ncontract C {}\n") == 1


@test
def every_import_form_counts():
    src = ('pragma solidity ^0.8.0;\nimport "./A.sol";\nimport {B, C as D} from "./B.sol";\n'
           'import * as E from "./E.sol";\nimport "./F.sol" as F;\ncontract X {}\n')
    assert imports_of(src) == 4


@test
def commented_import_does_not_count():
    src = 'pragma solidity ^0.8.0;\n// import "./A.sol";\n/* import "./B.sol";\n   import "./C.sol"; */\ncontract C {}\n'
    assert imports_of(src) == 0


@test
def import_inside_string_does_not_count():
    src = 'pragma solidity ^0.8.0;\ncontract C { string s = "import \\"./A.sol\\";"; }\n'
    assert imports_of(src) == 0


@test
def import_before_a_parse_error_still_counts():
    imports, code, out = run_wrapper('pragma solidity ^0.8.0;\nimport "./A.sol";\ncontract C { function f( {} }\n')
    assert code == 2 and imports == 1, out


@test
def import_count_does_not_eat_the_deadline():
    # the 634 KB timeout fixture: the count must stay far below the 10 % headroom the wrapper keeps for
    # SmartBugs (parsing the whole file took 38 s; tokenizing takes under 1 s)
    import time
    src = open(os.path.join(HERE, "..", "integration", "contracts", "timeout", "Slow.sol"), encoding="utf-8").read()
    start = time.time()
    imports, code, out = run_wrapper(src, name="Slow.sol", timeout=10)   # wrapper deadline: 9 s
    assert imports == 0 and code == 124, out
    assert time.time() - start < 15, f"{time.time() - start:.1f} s"


@test
def report_witness_matches_the_file():
    # SOLAST_REPORT <lines> <sha256> lets the parser notice a report truncated or altered between the container
    # and SmartBugs' copy of /output
    import hashlib
    r = run_wrapper_full(open(os.path.join(HERE, "..", "integration", "contracts", "v04", "ReentrancyPos.sol")).read())
    assert r["exit"] == 1 and r["ndjson"], r["out"]
    assert r["report"] == (r["ndjson"].count(b"\n"), hashlib.sha256(r["ndjson"]).hexdigest()), (r["report"], r["out"])
    assert r["report"][0] >= 1


@test
def report_witness_for_a_clean_file_is_zero_lines():
    import hashlib
    r = run_wrapper_full("pragma solidity ^0.8.0;\ncontract C {}\n")
    assert r["exit"] == 0 and r["ndjson"] == b"", r["out"]
    assert r["report"] == (0, hashlib.sha256(b"").hexdigest()), r["out"]


@test
def parse_error_leaves_an_empty_report_with_witness():
    import hashlib
    r = run_wrapper_full("pragma solidity ^0.8.0;\ncontract C { function f( {} }\n")
    assert r["exit"] == 2 and r["ndjson"] == b"" and r["report"] == (0, hashlib.sha256(b"").hexdigest()), r["out"]


@test
def no_report_witness_without_a_file():
    # killed at the deadline: SolAST never writes the report, so there is nothing to witness
    src = open(os.path.join(HERE, "..", "integration", "contracts", "timeout", "Slow.sol"), encoding="utf-8").read()
    r = run_wrapper_full(src, name="Slow.sol", timeout=3)
    assert r["exit"] == 124 and r["ndjson"] is None and r["report"] is None, r["out"]


@test
def deadline_stays_below_the_smartbugs_timeout():
    # 90 % of --timeout, rounded up, but never the whole allowance: for 2..10 s one second less, 1 s stays 1 s
    # (nothing smaller is possible), 0 = no deadline. The command line in $BIN/log shows the timeout used.
    src = "pragma solidity ^0.8.0;\ncontract C {}\n"
    for t, want in ((0, None), (1, 1), (2, 1), (5, 4), (9, 8), (10, 9), (11, 10), (30, 27), (600, 540)):
        r = run_wrapper_full(src, timeout=t)
        m = re.search(r"^(?:timeout (\d+) )?node ", r["bin_log"], re.M)
        assert m, (t, r["bin_log"])
        assert (int(m[1]) if m[1] else None) == want, (t, m[1], want)


@test
def exit_code_is_reported():
    imports, code, out = run_wrapper("pragma solidity ^0.8.0;\ncontract C {}\n")
    assert code == 0, out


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
