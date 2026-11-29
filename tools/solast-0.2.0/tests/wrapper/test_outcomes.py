#!/usr/bin/env python3
"""Outcomes of the wrapper do_solidity.sh, produced on demand: the unchanged script runs in the SolAST image as
SmartBugs starts it (harness.py), a stub node plays SolAST for the scan call (stubs/node), and the container log,
exit code and output go to the real parser.

Every case ends with the key assertion: an execution that did not finish normally is never recorded as a result
without errors and fails.

Needs Docker and the image. Run with SmartBugs' Python:
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import json
import os

import harness as H

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = "pragma solidity 0.8.24;\ncontract Case { function f() public {} }\n"
TESTS = []


def test(f):
    TESTS.append(f)
    return f


def record(line, name="Case.sol"):
    """one finding as SolAST's --json writes it"""
    return json.dumps({"finding_id": "abc", "file_path": f"/sb/{name}", "finding_type": "classic-reentrancy",
                       "severity": "error", "contract_name": "Case", "function_name": "f",
                       "source_location": {"line": line, "column": 8},
                       "message": "State modification after an external call",
                       "contract_hash": "sha256:0", "tier": "extended"})


ROWS = [record(2), record(3)]


def kinds(case):
    return [p.split()[0] for p in case.protocol]


def exit_line(case):
    return next((p for p in case.protocol if p.startswith("SOLAST_EXIT ")), None)


@test
def no_findings_is_clean():
    c = H.run_case(SOURCE)
    assert c.exit_code == 0 and H.clean(c), (c.exit_code, c.log)
    assert c.protocol[:2] == ["SOLAST_IMPORTS 0", "SOLAST_EXIT 0"] and c.protocol[2].startswith("SOLAST_REPORT 0 "), c.protocol
    H.never_clean_unless_complete(c, True)


@test
def findings_come_through():
    c = H.run_case(SOURCE, report=ROWS)
    assert c.exit_code == 1 and exit_line(c) == "SOLAST_EXIT 1", (c.exit_code, c.protocol)
    assert [(f["name"], f["line"], f["column"]) for f in c.findings] == [
        ("classic-reentrancy", 2, 9), ("classic-reentrancy", 3, 9)], c.findings
    H.never_clean_unless_complete(c, True)


@test
def scan_gets_only_the_configured_arguments():
    c = H.run_case(SOURCE)
    assert c.argv == ["/app/dist/cli.js", "scan", "--json", "--output", "/output/findings.ndjson", "/sb/Case.sol"], c.argv
    assert c.entrypoint == "'/sb/bin/do_solidity.sh' '/sb/Case.sol' '0' '/sb/bin'", c.entrypoint


@test
def no_timeout_means_no_deadline():
    c = H.run_case(SOURCE, timeout=0)
    assert c.bin_log.startswith("node "), c.bin_log
    H.never_clean_unless_complete(c, True)


@test
def timeout_sets_the_deadline():
    c = H.run_case(SOURCE, timeout=600)
    assert c.bin_log.startswith("timeout 540 node "), c.bin_log
    H.never_clean_unless_complete(c, True)


@test
def file_name_with_a_space():
    name = "My Case.sol"
    c = H.run_case(SOURCE, name=name, report=[record(2, name), record(3, name)])
    assert c.argv[-1] == "/sb/My Case.sol", c.argv
    assert len(c.findings) == 2 and c.exit_code == 1, (c.findings, c.log)
    H.never_clean_unless_complete(c, True)


@test
def import_count_uses_the_real_node():
    source = 'pragma solidity 0.8.24;\nimport "./A.sol";\nimport {B} from "./B.sol";\ncontract Case {}\n'
    c = H.run_case(source)
    assert c.protocol[0] == "SOLAST_IMPORTS 2", c.protocol
    assert any("2 import directive(s)" in i for i in c.infos), c.infos
    H.never_clean_unless_complete(c, True)


@test
def parse_error_is_an_error():
    c = H.run_case("contract {", mode="parse-error")
    assert c.exit_code == 2 and not c.findings, (c.exit_code, c.findings)
    assert any("could not parse" in e for e in c.errors) and not c.fails, (c.errors, c.fails)
    H.never_clean_unless_complete(c, False)


@test
def detector_error_is_a_fail():
    c = H.run_case(SOURCE, mode="detector-error")
    assert c.exit_code == 3 and c.fails, (c.exit_code, c.fails, c.errors)
    H.never_clean_unless_complete(c, False)


@test
def crash_is_a_fail():
    c = H.run_case(SOURCE, mode="crash")
    assert c.exit_code == 1 and c.fails and not c.findings, (c.exit_code, c.fails, c.findings)
    H.never_clean_unless_complete(c, False)


@test
def crash_after_a_report_is_a_fail():
    c = H.run_case(SOURCE, mode="crash-after-report", report=ROWS)
    assert c.exit_code == 1 and c.fails, (c.exit_code, c.fails, c.errors)
    H.never_clean_unless_complete(c, False)


@test
def findings_with_exit_0_is_a_fail():
    c = H.run_case(SOURCE, mode="ok-exit:0", report=ROWS)
    assert c.exit_code == 0 and c.fails, (c.exit_code, c.fails)
    H.never_clean_unless_complete(c, False)


@test
def exit_1_without_a_report_is_a_fail():
    c = H.run_case(SOURCE, mode="no-report:1")
    assert c.exit_code == 1 and c.fails and "SOLAST_REPORT" not in kinds(c), (c.exit_code, c.fails, c.protocol)
    H.never_clean_unless_complete(c, False)


@test
def exit_0_without_a_report_is_a_fail():
    c = H.run_case(SOURCE, mode="no-report:0")
    assert c.exit_code == 0 and c.fails, (c.exit_code, c.fails)
    H.never_clean_unless_complete(c, False)


@test
def unexplained_exit_is_a_fail():
    for code in (4, 137):
        c = H.run_case(SOURCE, mode=f"exit:{code}")
        assert c.exit_code == code and exit_line(c) == f"SOLAST_EXIT {code}" and c.fails, (code, c.exit_code, c.protocol, c.fails)
        H.never_clean_unless_complete(c, False)


@test
def node_not_found_is_a_fail():
    # the shell's code for "command not found"; SmartBugs reads a container exit code of 127 as its own
    # convention for a missing main contract, so the wrapper reports the real code in the log and exits 3
    c = H.run_case(SOURCE, mode="exit:127")
    assert c.exit_code == 3 and exit_line(c) == "SOLAST_EXIT 127" and c.fails, (c.exit_code, c.protocol, c.fails)
    H.never_clean_unless_complete(c, False)


@test
def hang_ends_at_the_deadline_as_an_error():
    c = H.run_case(SOURCE, mode="hang", timeout=5)
    assert exit_line(c) == "SOLAST_EXIT 124" and c.duration < 10, (c.protocol, c.duration)
    assert any("stopped at the timeout" in e for e in c.errors) and not c.findings, (c.errors, c.findings)
    H.never_clean_unless_complete(c, False)


@test
def slow_within_the_deadline_is_clean():
    c = H.run_case(SOURCE, mode="slow:2", timeout=30)
    assert c.exit_code == 0 and H.clean(c) and c.duration >= 2, (c.exit_code, c.log, c.duration)
    H.never_clean_unless_complete(c, True)


@test
def killed_from_outside_is_a_fail():
    # SolAST does not react to the wrapper's deadline: SmartBugs stops the container, there is no exit code
    c = H.run_case(SOURCE, mode="ignore-term", timeout=3, kill_after=8)
    assert c.exit_code is None and exit_line(c) is None, (c.exit_code, c.protocol)
    assert any("DOCKER_TIMEOUT" in x for x in c.fails) and not c.findings, (c.fails, c.findings)
    H.never_clean_unless_complete(c, False)


@test
def stub_and_real_node_agree_on_a_clean_file():
    source = open(os.path.join(HERE, "..", "integration", "contracts", "v08", "Clean.sol"), encoding="utf-8").read()
    real, stub = H.run_case(source, real=True), H.run_case(source)
    assert real.argv == [] and stub.argv, (real.argv, stub.argv)
    assert real.protocol == stub.protocol, (real.protocol, stub.protocol)   # an empty report has one sha256
    assert real.exit_code == stub.exit_code == 0 and H.clean(real) and H.clean(stub)
    assert real.bin_log == stub.bin_log, (real.bin_log, stub.bin_log)


@test
def image_missing_is_one_clear_message():
    saved = H.IMAGE
    H.IMAGE = "smartbugs/solast:no-such-tag"
    try:
        H.run_case(SOURCE)
        raise AssertionError("expected ImageMissing")
    except H.ImageMissing as e:
        assert "smartbugs/solast:no-such-tag" in str(e) and "docker build" in str(e), e
    finally:
        H.IMAGE = saved


if __name__ == "__main__":
    H.run_tests(TESTS)
