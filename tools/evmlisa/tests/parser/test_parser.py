#!/usr/bin/env python3
"""Unit tests for the parser of tools/evmlisa (no Docker needed).

Synthetic wrapper logs and output archives go directly into parser.parse(): one golden result per
finding type, and the ways a log or archive can be incomplete or malformed (mixed crash + timeout,
malformed reports, lost or duplicated warnings, names with spaces, missing results).

Run with SmartBugs' Python (the parser imports sb.parse_utils):
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import importlib.util
import io
import json
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
# the tool folder: smartbugs-tool/evmlisa in the integration repository, or tools/evmlisa itself
# when the tests live inside SmartBugs (tools/evmlisa/tests/parser)
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "smartbugs-tool", "evmlisa") if os.path.isdir(os.path.join(ROOT, "smartbugs-tool")) else ROOT
PARSER = os.path.join(TOOL, "parser.py")
spec = importlib.util.spec_from_file_location("evmlisa_parser", PARSER)
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

ZERO = {"reentrancy": 0, "tx_origin": 0, "tx_origin_possible": 0,
        "randomness_dependency": 0, "randomness_dependency_possible": 0}


def report(stats=None, **counts):
    v = dict(ZERO, **counts)
    return {"vulnerabilities": v, "statistics": stats or {"unsound_jumps": 0, "maybe_unsound_jumps": 0}}


def archive(files):
    """files: {name: object or raw bytes} -> tar bytes with output/<name>.json"""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for name, content in files.items():
            body = content if isinstance(content, bytes) else json.dumps(content).encode()
            info = tarfile.TarInfo(f"output/{name}.json")
            info.size = len(body)
            t.addfile(info, io.BytesIO(body))
    return buf.getvalue()


REENT = "Reentrancy attack at pc 601 (line 282) coming from pc 519 (line 246)."
TXO_D = "[DEFINITE] Tx.Origin attack at pc 220 (line 82)."
RND_P = "[POSSIBLE] Randomness dependency vulnerability at pc 96 (line 40)."

TESTS = []


def test(f):
    TESTS.append(f)
    return f


@test
def runtime_normal():
    log = ["EVMLISA_PLAN SimpleDAO", "EVMLISA_CONTRACT SimpleDAO exit=0", f"EVMLISA_WARNING SimpleDAO {REENT}"]
    f, i, e, x = P.parse(0, log, archive({"SimpleDAO": report(reentrancy=1)}))
    assert f == [{"name": "Reentrancy", "address": 601, "message": "SSTORE at pc 601 after CALL at pc 519"}], f
    assert not (i or e or x), (i, e, x)


@test
def solidity_multi_contract_with_interface_and_library():
    log = ["EVMLISA_MODE solidity", "EVMLISA_NO_CODE IBank", "EVMLISA_LINKED Bank 1",
           "EVMLISA_PLAN Bank", "EVMLISA_PLAN Helper",
           "EVMLISA_CONTRACT Bank exit=0", f"EVMLISA_WARNING Bank {REENT}", f"EVMLISA_WARNING Bank {RND_P}",
           "EVMLISA_CONTRACT Helper exit=0"]
    f, i, e, x = P.parse(0, log, archive({"Bank": report(reentrancy=1, randomness_dependency_possible=1),
                                          "Helper": report()}))
    assert sorted(d["name"] for d in f) == ["Randomness Dependency (possible)", "Reentrancy"], f
    assert all(d["contract"] == "Bank" and "address" not in d for d in f), f
    assert any("IBank has no runtime code" in s for s in i) and any("library placeholder" in s for s in i), i
    assert not (e or x), (e, x)


@test
def reentrancy_merged_per_sstore():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0",
           "EVMLISA_WARNING A Reentrancy attack at pc 515 (line 274) coming from pc 424 (line 217).",
           "EVMLISA_WARNING A Reentrancy attack at pc 515 (line 274) coming from pc 492 (line 256)."]
    f, i, e, x = P.parse(0, log, archive({"A": report(reentrancy=1)}))
    assert len(f) == 1 and f[0]["message"] == "SSTORE at pc 515 after CALL at pc 424, 492", f
    assert not x, x


@test
def duplicate_taint_lines_deduplicated():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0", f"EVMLISA_WARNING A {TXO_D}", f"EVMLISA_WARNING A {TXO_D}"]
    f, i, e, x = P.parse(0, log, archive({"A": report(tx_origin=1)}))
    assert len(f) == 1 and f[0]["name"] == "Tx.Origin", f
    assert not x, x


@test
def crash_then_timeout_both_reported():
    # A killed (137) without stack trace, then B times out
    log = ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_PLAN B",
           "EVMLISA_CONTRACT A exit=137", "EVMLISA_CONTRACT B exit=124", "EVMLISA_TIMEOUT B"]
    f, i, e, x = P.parse(137, log, None)
    assert any("terminated abnormally (exit 137" in s and "contract A" in s for s in x), x
    assert any("timeout (contract B)" in s for s in e), e


@test
def unexplained_nonzero_exit_keeps_generic_error():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=1"]
    f, i, e, x = P.parse(1, log, None)
    assert any("terminated abnormally (exit 1" in s for s in x), x
    assert "EXIT_CODE_1" in e, e


@test
def evmlisa_error_message_is_error_not_fail():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=1", "EVMLISA_ERROR A Bytecode is null or empty."]
    f, i, e, x = P.parse(1, log, None)
    assert "EVMLiSA: Bytecode is null or empty. (contract A)" in e and "EXIT_CODE_1" not in e, e
    assert not x, x


@test
def report_without_vulnerabilities_fails():
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"]
    f, i, e, x = P.parse(0, log, archive({"X": {"statistics": {}}}))
    assert any("unexpected format" in s for s in x), x


@test
def vulnerabilities_as_list_fails_without_exception():
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"]
    f, i, e, x = P.parse(0, log, archive({"X": {"vulnerabilities": [1, 2]}}))
    assert any("unexpected format" in s for s in x), x


@test
def lost_warning_is_a_fail():
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"]
    f, i, e, x = P.parse(0, log, archive({"X": report(reentrancy=1)}))
    assert any("0 Reentrancy findings but EVMLiSA counted 1" in s for s in x), x


@test
def planned_contract_without_result_fails():
    log = ["EVMLISA_MODE solidity", "EVMLISA_PLAN A", "EVMLISA_PLAN B", "EVMLISA_CONTRACT A exit=0"]
    f, i, e, x = P.parse(0, log, archive({"A": report()}))
    assert any("no EVMLiSA result for contract B" in s for s in x), x


@test
def name_with_space_is_a_protocol_violation_not_silence():
    # before the fix, do_runtime.sh used the raw file name; the parser must not stay silent
    log = ["EVMLISA_PLAN my contract", "EVMLISA_CONTRACT my contract exit=0", f"EVMLISA_WARNING my contract {REENT}"]
    f, i, e, x = P.parse(0, log, archive({"my contract": report(reentrancy=1)}))
    assert x, "expected fails"


@test
def warning_of_unannounced_contract_fails():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0", f"EVMLISA_WARNING Z {TXO_D}"]
    f, i, e, x = P.parse(0, log, archive({"A": report()}))
    assert any("not announced" in s for s in x), x


@test
def corrupt_archive_means_missing_report():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0"]
    f, i, e, x = P.parse(0, log, b"this is not a tar file")
    assert any("no EVMLiSA report" in s for s in x), x


@test
def solc_error_and_main_mismatch():
    f, i, e, x = P.parse(1, ["EVMLISA_SOLC_ERROR", "Error: Expected ';' but got 'function'"], None)
    assert any("compilation failed" in s for s in e) and "EXIT_CODE_1" not in e and not x, (e, x)
    f, i, e, x = P.parse(127, ["EVMLISA_MODE solidity", "Contract 'WrongName' not found in /sb/WrongName.sol"], None)
    assert any("option 'main'" in s for s in x), x


@test
def unknown_warning_and_unsound_cfg():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0", "EVMLISA_WARNING A something new"]
    f, i, e, x = P.parse(0, log, archive({"A": report(stats={"unsound_jumps": 2, "maybe_unsound_jumps": 1})}))
    assert any("unknown EVMLiSA warning" in s for s in x), x
    assert any("incomplete control-flow graph: 2 unsound and 1 maybe-unsound" in s for s in i), i


@test
def legacy_log_without_plan_lines():
    # results produced by the first wrapper version (2026-10-03, no EVMLISA_PLAN) must still re-parse cleanly
    log = ["EVMLISA_CONTRACT 11 exit=0", f"EVMLISA_WARNING 11 {REENT}"]
    f, i, e, x = P.parse(0, log, archive({"11": report(reentrancy=1)}))
    assert len(f) == 1 and not x and not e, (f, e, x)
    assert any("older wrapper" in s for s in i), i


@test
def wrapper_error_labelled_as_wrapper():
    f, i, e, x = P.parse(1, ["EVMLISA_ERROR NotHex invalid bytecode (not a hex string)"], None)
    assert e == {"EVMLiSA wrapper: invalid bytecode (not a hex string) (contract NotHex)"}, e
    assert not x, x


@test
def silent_run_is_a_fail():
    # e.g. a missing helper script: nothing announced, nothing explained
    f, i, e, x = P.parse(0, ["EVMLISA_MODE solidity"], None)
    assert any("no contract announced" in s for s in x), x
    f, i, e, x = P.parse(1, ["sh: 1: /sb/bin/prepare_bytecode.sh: not found"], None)
    assert any("no contract announced" in s for s in x), x


@test
def duplicate_result_and_unannounced_timeout():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=1", "EVMLISA_CONTRACT A exit=0", "EVMLISA_TIMEOUT Z"]
    f, i, e, x = P.parse(1, log, None)
    assert any("duplicate result for contract A" in s for s in x), x
    assert any("terminated abnormally (exit 1" in s for s in x), x
    assert any("contract Z, which was not announced" in s for s in x), x


# --- golden tests: exact SmartBugs results for synthetic logs and archives ---

TXO_P = "[POSSIBLE] Tx.Origin attack at pc 230 (line 90)."
RND_D = "[DEFINITE] Randomness dependency vulnerability at pc 77 (line 30)."
ALL_FIVE = [REENT, TXO_D, TXO_P, RND_D, RND_P]
ONE_OF_EACH = dict(reentrancy=1, tx_origin=1, tx_origin_possible=1,
                   randomness_dependency=1, randomness_dependency_possible=1)
MESSAGES = {
    "Randomness Dependency": "sink at pc 77 depends on a block attribute or balance",
    "Randomness Dependency (possible)": "sink at pc 96 depends on a block attribute or balance",
    "Reentrancy": "SSTORE at pc 601 after CALL at pc 519",
    "Tx.Origin": "JUMPI at pc 220 depends on tx.origin",
    "Tx.Origin (possible)": "JUMPI at pc 230 depends on tx.origin",
}


@test
def test_golden_every_finding_type_runtime():
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"] + [f"EVMLISA_WARNING X {w}" for w in ALL_FIVE]
    f, i, e, x = P.parse(0, log, archive({"X": report(**ONE_OF_EACH)}))
    assert sorted(f, key=lambda d: d["name"]) == [
        {"name": "Randomness Dependency", "address": 77, "message": MESSAGES["Randomness Dependency"]},
        {"name": "Randomness Dependency (possible)", "address": 96,
         "message": MESSAGES["Randomness Dependency (possible)"]},
        {"name": "Reentrancy", "address": 601, "message": MESSAGES["Reentrancy"]},
        {"name": "Tx.Origin", "address": 220, "message": MESSAGES["Tx.Origin"]},
        {"name": "Tx.Origin (possible)", "address": 230, "message": MESSAGES["Tx.Origin (possible)"]},
    ], f
    # no fail = the parsed counts equal EVMLiSA's JSON counts for all five types
    assert (i, e, x) == (set(), set(), set()), (i, e, x)


@test
def test_golden_every_finding_type_solidity():
    # Solidity mode: the contract is kept, the pc stays in the message, no source location is invented
    log = (["EVMLISA_MODE solidity", "EVMLISA_PLAN Bank", "EVMLISA_CONTRACT Bank exit=0"]
           + [f"EVMLISA_WARNING Bank {w}" for w in ALL_FIVE])
    f, i, e, x = P.parse(0, log, archive({"Bank": report(**ONE_OF_EACH)}))
    assert sorted(f, key=lambda d: d["name"]) == [
        {"name": name, "contract": "Bank", "message": MESSAGES[name]} for name in sorted(MESSAGES)
    ], f
    assert all(set(d) == {"name", "contract", "message"} for d in f), f
    assert (i, e, x) == (set(), set(), set()), (i, e, x)


@test
def test_three_calls_one_sstore_lists_all_pcs():
    log = ["EVMLISA_PLAN A", "EVMLISA_CONTRACT A exit=0"] + [
        f"EVMLISA_WARNING A Reentrancy attack at pc 515 (line 274) coming from pc {pc} (line 1)."
        for pc in (492, 424, 510)]
    f, i, e, x = P.parse(0, log, archive({"A": report(reentrancy=1)}))
    assert f == [{"name": "Reentrancy", "address": 515,
                  "message": "SSTORE at pc 515 after CALL at pc 424, 492, 510"}], f
    assert (i, e, x) == (set(), set(), set()), (i, e, x)


@test
def test_count_mismatch_extra_finding_fails():
    # two distinct warnings but EVMLiSA counted one: a fail, and nothing is dropped
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0", f"EVMLISA_WARNING X {TXO_D}",
           "EVMLISA_WARNING X [DEFINITE] Tx.Origin attack at pc 300 (line 99)."]
    f, i, e, x = P.parse(0, log, archive({"X": report(tx_origin=1)}))
    assert x == {"parser: 2 Tx.Origin findings but EVMLiSA counted 1 (contract X)"}, x
    assert sorted(d["address"] for d in f) == [220, 300], f
    assert not e, e


@test
def test_missing_tar_output_fails():
    f, i, e, x = P.parse(0, ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"], None)
    assert x == {"no EVMLiSA report (contract X)"}, x
    assert f == [] and not e, (f, e)


@test
def test_malformed_json_report_fails():
    f, i, e, x = P.parse(0, ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"], archive({"X": b"{not json"}))
    assert x == {"EVMLiSA report has an unexpected format (contract X)"}, x
    assert f == [] and not e, (f, e)


@test
def test_malformed_protocol_lines_fail():
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=abc", "EVMLISA_PLAN"]
    f, i, e, x = P.parse(0, log, archive({"X": report()}))
    assert x == {"parser: malformed protocol line 'EVMLISA_CONTRACT X exit=abc'",
                 "parser: malformed protocol line 'EVMLISA_PLAN'",
                 "no EVMLiSA result for contract X"}, x
    assert f == [], f


@test
def test_near_miss_warning_text_fails():
    # the warning text without "(line n)", as a later EVMLiSA version might print it
    text = "Reentrancy attack at pc 601 coming from pc 519."
    log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0", f"EVMLISA_WARNING X {text}"]
    f, i, e, x = P.parse(0, log, archive({"X": report(reentrancy=1)}))
    assert x == {f"parser: unknown EVMLiSA warning '{text}' (contract X)",
                 "parser: 0 Reentrancy findings but EVMLiSA counted 1 (contract X)"}, x
    assert f == [], f


@test
def test_one_token_drift_in_any_warning_text_fails():
    # each text differs from a known warning by one token; none may be read as a finding
    drifted = [
        "Reentrancy attack at pc 601 coming from pc 519 (line 246).",            # first "(line n)" gone
        "Reentrancy attack at pc 601 (line 282) coming from pc 519 (line 246)",   # final full stop gone
        "Reentrancy attack at pc 601 (line 282) coming from pc 519 (line 246). Depth 2.",   # text appended
        "Reentrancy attack at pc 0x259 (line 282) coming from pc 519 (line 246).",          # pc in hex
        "[DEFINITE] Tx.Origin attack at pc 220.",                                 # "(line n)" gone
        "[PROBABLE] Tx.Origin attack at pc 220 (line 82).",                       # new certainty level
        "Tx.Origin attack at pc 220 (line 82).",                                  # certainty level gone
        "[POSSIBLE] Randomness dependency vulnerability at pc 96.",               # "(line n)" gone
        "[LIKELY] Randomness dependency vulnerability at pc 96 (line 40).",       # new certainty level
        "[POSSIBLE] Randomness dependency at pc 96 (line 40).",                   # a word gone
    ]
    for text in drifted:
        log = ["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0", f"EVMLISA_WARNING X {text}"]
        f, i, e, x = P.parse(0, log, archive({"X": report()}))
        assert f == [], (text, f)
        assert x == {f"parser: unknown EVMLiSA warning '{text}' (contract X)"}, (text, x)


@test
def test_duplicate_warnings_are_deduplicated_exactly():
    # every warning printed twice (and one reentrancy pair three times): one finding each
    log = (["EVMLISA_PLAN X", "EVMLISA_CONTRACT X exit=0"]
           + [f"EVMLISA_WARNING X {w}" for w in ALL_FIVE + ALL_FIVE + [REENT]])
    f, i, e, x = P.parse(0, log, archive({"X": report(**ONE_OF_EACH)}))
    assert sorted((d["name"], d["address"], d["message"]) for d in f) == [
        ("Randomness Dependency", 77, MESSAGES["Randomness Dependency"]),
        ("Randomness Dependency (possible)", 96, MESSAGES["Randomness Dependency (possible)"]),
        ("Reentrancy", 601, MESSAGES["Reentrancy"]),
        ("Tx.Origin", 220, MESSAGES["Tx.Origin"]),
        ("Tx.Origin (possible)", 230, MESSAGES["Tx.Origin (possible)"]),
    ], f
    assert (i, e, x) == (set(), set(), set()), (i, e, x)


@test
def test_container_killed_is_fail():
    # SmartBugs killed the container (exit code None) after the contract was announced
    f, i, e, x = P.parse(None, ["EVMLISA_PLAN X"], None)
    assert "DOCKER_TIMEOUT" in x and "no EVMLiSA result for contract X" in x, x
    assert f == [] and e == set(), (f, e)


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
