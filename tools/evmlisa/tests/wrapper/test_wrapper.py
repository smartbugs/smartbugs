#!/usr/bin/env python3
"""Edge cases of the wrapper scripts (the scripts folder of tools/evmlisa), run in the image.

Every case starts the unchanged scripts like SmartBugs does (see harness.py), with a stub java
and a stub solc, and checks three things: the EVMLISA_* lines the wrapper printed, what EVMLiSA
would have been given (arguments and bytecode), and the result the real parser makes of it.

Every case ends with assert_not_clean(): an execution that did not finish for every announced
contract must reach SmartBugs with at least one error or fail, never as a clean result without
findings.

Needs Docker with the image smartbugs/evmlisa:44ae6dd; about 45 seconds.
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import assert_not_clean, complete, run_case, run_tests  # noqa: E402

CODE = "6080604052600a600b01ff"   # any valid hex with letters; the stub java does not analyse it
SEEN = "0x" + CODE                # what EVMLiSA must be given: 0x + lowercase digits, no newline
CLEAN = ([], set(), set(), set())
REENT = "Reentrancy attack at pc 601 (line 282) coming from pc 519 (line 246)."
TXO_D = "[DEFINITE] Tx.Origin attack at pc 220 (line 82)."
TIMEOUT = 3                       # seconds; the wrapper stops EVMLiSA at 90 %, rounded up: 3 s

TESTS = []


def test(f):
    TESTS.append(f)
    return f


def runtime_ok(case, name="X"):
    assert case.protocol == [f"EVMLISA_PLAN {name}", f"EVMLISA_CONTRACT {name} exit=0"], case.log
    assert case.exit_code == 0, case.exit_code
    assert case.hex_seen == {name: SEEN}, case.hex_seen
    assert case.parsed == CLEAN, case.parsed
    assert complete(case)
    assert_not_clean(case)


def rejected(case, message):
    """Input refused before EVMLiSA is started: one wrapper error, no fail, no clean result."""
    assert case.protocol == [f"EVMLISA_ERROR X {message}"], case.log
    assert case.exit_code == 1, case.exit_code
    assert case.argv == {}, case.argv           # EVMLiSA never ran
    assert case.findings == [] and case.fails == set(), case.parsed
    assert case.errors == {f"EVMLiSA wrapper: {message} (contract X)"}, case.errors
    assert_not_clean(case)


# --- runtime bytecode: what is accepted, what is refused ---

@test
def test_runtime_plain():
    runtime_ok(run_case("runtime", CODE + "\n"))


@test
def test_runtime_with_0x():
    runtime_ok(run_case("runtime", "0x" + CODE))


@test
def test_runtime_uppercase_0X():
    runtime_ok(run_case("runtime", "0X" + CODE.upper()))


@test
def test_runtime_inner_whitespace_and_crlf():
    runtime_ok(run_case("runtime", f"{CODE[:2]} {CODE[2:4]}\t{CODE[4:8]} {CODE[8:]}\r\n"))


@test
def test_runtime_second_line_ignored():
    runtime_ok(run_case("runtime", CODE + "\nzz\n"))


@test
def test_runtime_empty():
    rejected(run_case("runtime", "\n"), "empty bytecode")
    rejected(run_case("runtime", ""), "empty bytecode")
    rejected(run_case("runtime", "0x \t\r\n"), "empty bytecode")


@test
def test_runtime_odd_length():
    rejected(run_case("runtime", CODE + "6"), "invalid bytecode (odd number of hex digits)")


@test
def test_runtime_not_hex():
    rejected(run_case("runtime", "60zz"), "invalid bytecode (not a hex string)")


@test
def test_runtime_bom_is_not_hex():
    # a UTF-8 byte-order mark (U+FEFF) before the code
    rejected(run_case("runtime", chr(0xFEFF) + CODE), "invalid bytecode (not a hex string)")


@test
def test_runtime_name_with_space():
    # the name is a label in the protocol lines and file names: it must stay one token
    case = run_case("runtime", CODE, filename="My Contract.rt.hex")
    runtime_ok(case, "My_Contract")
    assert sorted(case.output_files) == ["My_Contract.json", "My_Contract.log"], case.output_files


@test
def test_runtime_warnings_and_counts():
    # coloured EVMLiSA log lines become findings; the counts agree with the JSON report
    case = run_case("runtime", CODE, warnings={"X": [REENT, TXO_D, REENT]},
                    counts={"X": {"reentrancy": 1, "tx_origin": 1}})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0", f"EVMLISA_WARNING X {REENT}",
                             f"EVMLISA_WARNING X {TXO_D}", f"EVMLISA_WARNING X {REENT}"], case.log
    assert sorted(case.findings, key=lambda d: d["name"]) == [
        {"name": "Reentrancy", "address": 601, "message": "SSTORE at pc 601 after CALL at pc 519"},
        {"name": "Tx.Origin", "address": 220, "message": "JUMPI at pc 220 depends on tx.origin"}], case.findings
    assert (case.infos, case.errors, case.fails) == (set(), set(), set()), case.parsed
    assert "\033" in case.output_files["X.log"]    # the raw log keeps EVMLiSA's colours
    assert_not_clean(case)


# --- Solidity: several contracts, --main, library placeholders, compiler errors ---

@test
def test_sol_multiple_contracts():
    case = run_case("solidity", "contract A {} contract B {} interface IFace {}",
                    solc_out={"A": CODE, "B": CODE, "IFace": ""})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_PLAN B", "EVMLISA_NO_CODE IFace",
                             "EVMLISA_CONTRACT A exit=0", "EVMLISA_CONTRACT B exit=0"], case.log
    assert case.exit_code == 0, case.exit_code
    assert case.solc_argv == ["--bin-runtime", "-o", "/tmp/evmlisa-solc", "/sb/X.sol"], case.solc_argv
    assert case.hex_seen == {"A": SEEN, "B": SEEN}, case.hex_seen
    assert case.parsed == ([], {"contract IFace has no runtime code (interface or abstract)"}, set(), set()), case.parsed
    assert sorted(case.output_files) == ["A.json", "A.log", "B.json", "B.log", "solc-output.log"], case.output_files
    assert_not_clean(case)


@test
def test_sol_findings_keep_their_contract():
    case = run_case("solidity", "", solc_out={"A": CODE, "B": CODE},
                    warnings={"B": [TXO_D]}, counts={"B": {"tx_origin": 1}})
    assert case.findings == [{"name": "Tx.Origin", "contract": "B",
                              "message": "JUMPI at pc 220 depends on tx.origin"}], case.findings
    assert (case.infos, case.errors, case.fails) == (set(), set(), set()), case.parsed
    assert_not_clean(case)


@test
def test_sol_only_interface_or_abstract():
    case = run_case("solidity", "interface IFace {}", solc_out={"IFace": ""})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_NO_CODE IFace",
                             "EVMLISA_ERROR - no contract with runtime code"], case.log
    assert case.exit_code == 1 and case.argv == {}, (case.exit_code, case.argv)
    assert case.findings == [] and case.fails == set(), case.parsed
    assert case.errors == {"EVMLiSA wrapper: no contract with runtime code"}, case.errors
    assert_not_clean(case)


@test
def test_sol_main_present():
    case = run_case("solidity", "", filename="A.sol", main=1, solc_out={"A": CODE, "B": CODE, "IFace": ""})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0"], case.log
    assert case.exit_code == 0 and sorted(case.argv) == ["A"], (case.exit_code, case.argv)
    assert case.parsed == CLEAN, case.parsed
    assert_not_clean(case)


@test
def test_sol_main_missing():
    case = run_case("solidity", "", filename="Z.sol", main=1, solc_out={"A": CODE})
    assert case.log == ["EVMLISA_MODE solidity", "Contract 'Z' not found in /sb/Z.sol"], case.log
    assert case.exit_code == 127 and case.argv == {}, (case.exit_code, case.argv)
    assert case.findings == [] and any("option 'main'" in s for s in case.fails), case.parsed
    assert_not_clean(case)


@test
def test_sol_unlinked_placeholder_05():
    # solc >= 0.5: "__$<34 hex digits>$__" in the code, and a comment line after it
    code = "73" + "__$" + "a" * 34 + "$__" + "5050"
    case = run_case("solidity", "", solc_out={"L": code + "\n\n// $" + "a" * 34 + "$ -> /sb/X.sol:MathLib\n"})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_LINKED L 1", "EVMLISA_PLAN L",
                             "EVMLISA_CONTRACT L exit=0"], case.log
    assert case.hex_seen == {"L": "0x73" + "0" * 40 + "5050"}, case.hex_seen
    assert case.parsed == ([], {"1 unlinked library placeholder(s) replaced by the zero address (contract L)"},
                           set(), set()), case.parsed
    assert_not_clean(case)


@test
def test_sol_unlinked_placeholder_04_with_space():
    # solc 0.4.x builds the placeholder from the source path, which may contain spaces
    placeholder = "__/sb/My Lib.sol:MathLib".ljust(40, "_")
    case = run_case("solidity", "", solc_out={"L": "73" + placeholder + "5050" + "73" + placeholder + "50"})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_LINKED L 2", "EVMLISA_PLAN L",
                             "EVMLISA_CONTRACT L exit=0"], case.log
    assert case.hex_seen == {"L": "0x73" + "0" * 40 + "5050" + "73" + "0" * 40 + "50"}, case.hex_seen
    assert case.infos == {"2 unlinked library placeholder(s) replaced by the zero address (contract L)"}, case.infos
    assert case.errors == set() and case.fails == set(), case.parsed
    assert_not_clean(case)


@test
def test_sol_compile_failure():
    case = run_case("solidity", "contract X { uint x function f() {} }", solc_fail=True)
    assert case.protocol == ["EVMLISA_SOLC_ERROR"], case.log
    assert case.log[1].endswith("Error: Expected ';' but got 'function'"), case.log
    assert case.exit_code == 1 and case.argv == {}, (case.exit_code, case.argv)
    assert case.findings == [] and case.fails == set(), case.parsed
    assert case.errors == {"solc: compilation failed (see solc-output.log)"}, case.errors
    assert "Expected ';'" in case.output_files["solc-output.log"], case.output_files
    assert_not_clean(case)


@test
def test_sol_one_invalid_contract_marks_task():
    # one contract of the file is refused, the other analysed: the task must not look complete
    case = run_case("solidity", "", solc_out={"A": CODE, "B": CODE + "6"})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_PLAN A",
                             "EVMLISA_ERROR B invalid bytecode (odd number of hex digits)",
                             "EVMLISA_CONTRACT A exit=0"], case.log
    assert case.exit_code == 1 and sorted(case.argv) == ["A"], (case.exit_code, case.argv)
    assert case.errors == {"EVMLiSA wrapper: invalid bytecode (odd number of hex digits) (contract B)"}, case.errors
    assert case.fails == set(), case.fails
    assert_not_clean(case)


# --- outcomes of EVMLiSA: timeout, crash, handled error, unexplained exit, deadline ---

@test
def test_evmlisa_timeout():
    case = run_case("runtime", CODE, timeout=TIMEOUT, java={"X": "hang"})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=124", "EVMLISA_TIMEOUT X"], case.log
    assert case.exit_code == 124, case.exit_code
    assert case.parsed == ([], set(), {"analysis stopped at the timeout (contract X)"}, set()), case.parsed
    # stopped by the wrapper's own deadline (whole seconds, so up to one second early), not by the harness
    assert TIMEOUT - 1 <= case.duration < TIMEOUT + 10, case.duration
    assert not complete(case)
    assert_not_clean(case)


@test
def test_evmlisa_crash():
    case = run_case("runtime", CODE, java={"X": "crash"})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=1"], case.log
    assert case.log[2] == 'Exception in thread "main" java.lang.NullPointerException', case.log   # stack trace shown
    assert case.exit_code == 1, case.exit_code
    assert case.findings == [], case.findings
    assert any(s.startswith("exception (") for s in case.fails), case.fails
    assert "EVMLiSA terminated abnormally (exit 1, contract X)" in case.fails, case.fails
    assert "EXIT_CODE_1" in case.errors, case.errors
    assert_not_clean(case)


@test
def test_evmlisa_handled_error():
    case = run_case("runtime", CODE, java={"X": "error"})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=1",
                             "EVMLISA_ERROR X Bytecode is null or empty."], case.log
    assert case.exit_code == 1, case.exit_code
    assert case.parsed == ([], set(), {"EVMLiSA: Bytecode is null or empty. (contract X)"}, set()), case.parsed
    assert_not_clean(case)


@test
def test_evmlisa_unexplained_exit():
    case = run_case("runtime", CODE, java={"X": "exit:3"})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=3"], case.log
    assert case.exit_code == 3, case.exit_code
    assert case.findings == [], case.findings
    assert case.fails == {"EVMLiSA terminated abnormally (exit 3, contract X)"}, case.fails
    assert case.errors == {"EXIT_CODE_3"}, case.errors
    assert_not_clean(case)


@test
def test_evmlisa_exit_127_is_not_main_mismatch():
    # 127 from java ("command not found") must not be read as SmartBugs' --main convention
    case = run_case("runtime", CODE, java={"X": "exit:127"})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=127"], case.log
    assert case.exit_code == 2, case.exit_code
    assert any(s.startswith("EVMLiSA terminated abnormally (exit 127") for s in case.fails), case.fails
    assert not any("option 'main'" in s for s in case.fails), case.fails
    assert_not_clean(case)


@test
def test_exit_0_without_report_is_a_fail():
    # EVMLiSA claims success but wrote no JSON report: not a clean result
    case = run_case("runtime", CODE, java={"X": "exit:0"})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"], case.log
    assert case.exit_code == 0 and case.findings == [], (case.exit_code, case.findings)
    assert case.fails == {"EVMLiSA report has an unexpected format (contract X)"}, case.fails
    assert not complete(case)
    assert_not_clean(case)


@test
def test_container_killed_by_smartbugs():
    # EVMLiSA ignores the wrapper's timeout, so SmartBugs' own timeout stops the container: there
    # is no exit code and the log ends after the announcement. A fail, never a clean result.
    case = run_case("runtime", CODE, timeout=10, java={"X": "ignore-term"}, kill_after=10)
    assert case.exit_code is None, case.exit_code
    assert case.log == ["EVMLISA_PLAN X"], case.log
    assert case.findings == [], case.findings
    assert "DOCKER_TIMEOUT" in case.fails and "no EVMLiSA result for contract X" in case.fails, case.fails
    assert not complete(case)
    assert_not_clean(case)


@test
def test_timeout_after_partial_warnings():
    # warnings printed before the timeout are kept, and the result still carries the timeout
    case = run_case("runtime", CODE, timeout=TIMEOUT, java={"X": "slow:30"}, warnings={"X": [REENT]})
    assert case.protocol == ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=124", f"EVMLISA_WARNING X {REENT}",
                             "EVMLISA_TIMEOUT X"], case.log
    assert case.exit_code == 124, case.exit_code
    assert case.findings == [{"name": "Reentrancy", "address": 601,
                              "message": "SSTORE at pc 601 after CALL at pc 519"}], case.findings
    assert case.errors == {"analysis stopped at the timeout (contract X)"} and case.fails == set(), case.parsed
    assert_not_clean(case)


@test
def test_deadline_exhausted_before_second_contract():
    # A uses up the budget of the file: B is never started, and both are reported as timed out
    case = run_case("solidity", "", timeout=TIMEOUT, solc_out={"A": CODE, "B": CODE}, java={"A": "hang"})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_PLAN B",
                             "EVMLISA_CONTRACT A exit=124", "EVMLISA_TIMEOUT A", "EVMLISA_TIMEOUT B"], case.log
    assert case.exit_code == 124 and sorted(case.argv) == ["A"], (case.exit_code, case.argv)
    assert case.parsed == ([], set(), {"analysis stopped at the timeout (contract A)",
                                       "analysis stopped at the timeout (contract B)"}, set()), case.parsed
    assert case.duration < TIMEOUT + 10, case.duration
    assert_not_clean(case)


@test
def test_deadline_exhausted_keeps_first_result():
    case = run_case("solidity", "", timeout=TIMEOUT, solc_out={"A": CODE, "B": CODE},
                    java={"A": "slow:30"}, warnings={"A": [REENT]})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_PLAN B",
                             "EVMLISA_CONTRACT A exit=124", f"EVMLISA_WARNING A {REENT}",
                             "EVMLISA_TIMEOUT A", "EVMLISA_TIMEOUT B"], case.log
    assert sorted(case.argv) == ["A"], case.argv
    assert case.findings == [{"name": "Reentrancy", "contract": "A",
                              "message": "SSTORE at pc 601 after CALL at pc 519"}], case.findings
    assert case.errors == {"analysis stopped at the timeout (contract A)",
                           "analysis stopped at the timeout (contract B)"}, case.errors
    assert case.fails == set(), case.fails
    assert_not_clean(case)


@test
def test_finished_contract_then_timeout_of_the_next():
    # A finishes with a finding, B times out: A's result is complete, the task is not
    case = run_case("solidity", "", timeout=TIMEOUT, solc_out={"A": CODE, "B": CODE}, java={"B": "hang"},
                    warnings={"A": [TXO_D]}, counts={"A": {"tx_origin": 1}})
    assert case.protocol == ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_PLAN B",
                             "EVMLISA_CONTRACT A exit=0", f"EVMLISA_WARNING A {TXO_D}",
                             "EVMLISA_CONTRACT B exit=124", "EVMLISA_TIMEOUT B"], case.log
    assert case.exit_code == 124, case.exit_code
    assert [d["contract"] for d in case.findings] == ["A"], case.findings
    assert case.errors == {"analysis stopped at the timeout (contract B)"} and case.fails == set(), case.parsed
    assert_not_clean(case)


if __name__ == "__main__":
    run_tests(TESTS)
