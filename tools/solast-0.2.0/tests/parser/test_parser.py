#!/usr/bin/env python3
"""Unit tests for smartbugs-tool/solast-0.2.0/parser.py (no Docker needed).

Run with SmartBugs' Python (the parser imports sb.parse_utils, the tests read findings.yaml with yaml):
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" tests/parser/test_parser.py
"""
import collections
import importlib.util
import io
import json
import os
import sys
import tarfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
# the tool folder: smartbugs-tool/solast-0.2.0 in the integration repository, or tools/solast-0.2.0 itself when
# the tests live inside SmartBugs (tools/solast-0.2.0/tests/parser)
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "smartbugs-tool", "solast-0.2.0") if os.path.isdir(os.path.join(ROOT, "smartbugs-tool")) else ROOT
spec = importlib.util.spec_from_file_location("solast_parser", os.path.join(TOOL, "parser.py"))
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

TESTS = []


def test(f):
    TESTS.append(f)
    return f


def archive(lines):
    """lines: list of NDJSON lines (str) -> tar bytes with output/findings.ndjson; None = no file"""
    if lines is None:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as t:
            info = tarfile.TarInfo("output")
            info.type = tarfile.DIRTYPE
            t.addfile(info)
        return buf.getvalue()
    body = ("\n".join(lines) + ("\n" if lines else "")).encode()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo("output/findings.ndjson")
        info.size = len(body)
        t.addfile(info, io.BytesIO(body))
    return buf.getvalue()


def nd(rule="classic-reentrancy", line=16, column=8, severity="error", contract="Vault", function="withdraw",
       tier="extended", message="State modification after an external call", path="/sb/x.sol", **extra):
    d = {"finding_id": "abc", "file_path": path, "finding_type": rule, "severity": severity,
         "contract_name": contract, "function_name": function,
         "source_location": {"line": line, "column": column}, "message": message,
         "contract_hash": "sha256:0", "tier": tier}
    d.update(extra)
    return json.dumps(d)


@test
def findings_match_yaml():
    # FINDINGS, findings.yaml and the image's rule list are generated together (scripts/gen_findings.py)
    y = yaml.safe_load(open(os.path.join(TOOL, "findings.yaml")))
    assert set(y) == P.FINDINGS, (set(y) ^ P.FINDINGS)
    assert len(P.FINDINGS) == 313, len(P.FINDINGS)
    assert y["classic-reentrancy"]["classification"] == "SWC-107, DASP-1", y["classic-reentrancy"]
    # rule level = SolAST's own SARIF defaultConfiguration.level (constant "warning" for the curated rules);
    # no severity: that comes with each finding
    assert y["classic-reentrancy"]["level"] == "warning" and "severity" not in y["classic-reentrancy"], y["classic-reentrancy"]
    assert collections.Counter(v["level"] for v in y.values()) == {"error": 43, "warning": 266, "note": 4}
    # SolAST's false-positive table (fp-rates.json), generated from the image with the rule list
    assert len(P.FP_RATES) == 68 and P.FP_RATES["classic-reentrancy"] == 100 and P.FP_RATES["integer-overflow"] == 5.91, \
        (len(P.FP_RATES), P.FP_RATES.get("classic-reentrancy"), P.FP_RATES.get("integer-overflow"))
    assert y["classic-reentrancy"]["descr_short"].startswith("State modification after an external call")
    assert "classification" not in y["avs-slashing-without-quorum-check"]
    # composite rule: zero-address, domain, nonce (replay, SWC-121) and high-s malleability (SWC-117) findings;
    # no DASP class for signature rules (DASP-9 is "short address attack")
    assert y["token-incorrect-signature-verification"]["classification"] == "SWC-117, SWC-121", \
        y["token-incorrect-signature-verification"]
    assert y["signature-replay"]["classification"] == "SWC-121", y["signature-replay"]
    assert not any("DASP-9" in v.get("classification", "") for v in y.values())
    # the rule fires on explicitly public _mint/_burn/_transfer without authorization: access control, not SWC-100
    assert y["wrong-function-visibility"]["classification"] == "DASP-2", y["wrong-function-visibility"]
    # the rule's only message is about USDT-class tokens without a bool return (a compatibility issue), not SWC-104
    assert "classification" not in y["erc20-unchecked-non-standard-return"], y["erc20-unchecked-non-standard-return"]
    assert sum("classification" in v for v in y.values()) == 93, sum("classification" in v for v in y.values())


@test
def normal_findings():
    rows = [nd(), nd(rule="check-effects-interactions", severity="warning", column=0)]
    log = ["SOLAST_IMPORTS 0", "SOLAST_EXIT 1", witness(rows)]
    f, i, e, x = P.parse(1, log, archive(rows))
    # SolAST's --json columns are zero-based (@solidity-parser loc.column); SmartBugs/SARIF columns are
    # one-based, so column 8 in the NDJSON is column 9 in the result, and column 0 (line start) is 1
    # level as SolAST's own SARIF emits it: high -> error, then the false-positive downgrade (both rules are
    # at 100 % in fp-rates.json, > 15 -> note)
    assert f[0] == {"name": "classic-reentrancy", "severity": "high", "level": "note", "contract": "Vault",
                    "function": "withdraw", "line": 16, "column": 9,
                    "message": "State modification after an external call",
                    "tier": "extended", "filename": "x.sol"}, f[0]
    assert f[1]["severity"] == "medium" and f[1]["level"] == "note" and f[1]["column"] == 1, f[1]
    assert not (i or e or x), (i, e, x)


@test
def column_missing_is_omitted_and_negative_is_malformed():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd(column=None), nd(rule="a", column=-1)])], archive([nd(column=None), nd(rule="a", column=-1)]))
    assert len(f) == 1 and "column" not in f[0], f
    assert any(s.startswith("malformed NDJSON line 2:") and "column" in s for s in x), x


@test
def severity_normalised():
    rows = [nd(severity=s, rule=r) for s, r in (("critical", "a"), ("high", "b"), ("medium", "c"), ("low", "d"),
                                                 ("informational", "e"), ("error", "f"), ("warning", "g"), ("info", "h"))]
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows))
    assert [d["severity"] for d in f] == ["critical", "high", "medium", "low", "informational", "high", "medium", "informational"], f
    # rules a-h have no false-positive rate, so the level is the plain severity mapping
    assert [d["level"] for d in f] == ["error", "error", "warning", "note", "note", "error", "warning", "note"], f
    # SolAST treats an unknown label as high (normalizeSeverity default); the parser keeps the text and says so
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd(severity="weird", rule="a")])], archive([nd(severity="weird", rule="a")]))
    assert f[0]["severity"] == "weird" and f[0]["level"] == "error" and any("unknown severity label 'weird'" in s for s in i), (f, i)


@test
def fp_downgrade_after_normalisation():
    # sarifLevelForFinding (src/formatters/sarif.ts): rate > 15 -> error/warning become note; rate > 5 -> error becomes warning
    assert P.sarif_level("classic-reentrancy", "error") == "note"        # alias label, rate 100
    assert P.sarif_level("integer-overflow", "high") == "warning"         # rate 5.91
    assert P.sarif_level("integer-overflow", "medium") == "warning"       # warning is not downgraded below 15
    assert P.sarif_level("unchecked-external-call", "critical") == "error"  # rate 2.6, below the threshold
    assert P.sarif_level("arbitrary-call", "high") == "error"             # rate 0
    assert P.sarif_level("no-such-rule", "low") == "note"


@test
def fp_threshold_is_strict():
    # SolAST compares with ">" on both thresholds (5 and 15)
    saved = P.FP_RATES
    try:
        P.FP_RATES = {"r5": 5, "r15": 15}
        assert P.sarif_level("r5", "high") == "error"
        assert P.sarif_level("r15", "high") == "warning"
        assert P.sarif_level("r15", "medium") == "warning"
    finally:
        P.FP_RATES = saved


@test
def unknown_label_gets_solast_level():
    assert P.sarif_level("a", "weird") == "error"
    assert P.sarif_level("classic-reentrancy", "weird") == "note"


@test
def exit_1_is_not_an_error():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd()])], archive([nd()]))
    assert "EXIT_CODE_1" not in e and not x, (e, x)


@test
def no_findings_clean():
    f, i, e, x = P.parse(0, ["SOLAST_IMPORTS 0", "SOLAST_EXIT 0", witness([])], archive([]))
    assert f == [] and not (i or e or x), (f, i, e, x)


@test
def imports_reported_as_info():
    f, i, e, x = P.parse(0, ["SOLAST_IMPORTS 2", "SOLAST_EXIT 0", witness([])], archive([]))
    assert any("2 import directive(s)" in s and "not analysed" in s for s in i), i


@test
def parse_error_is_error_not_fail():
    log = ["SOLAST_IMPORTS 0", "error: /sb/Broken.sol: could not parse: mismatched input '{' expecting {'from', ')'} (3:14)", "SOLAST_EXIT 2", witness([])]
    f, i, e, x = P.parse(2, log, archive([]))
    assert any(s.startswith("SolAST could not parse the file: mismatched input") for s in e), e
    assert "EXIT_CODE_2" not in e and not x and f == [], (e, x, f)


@test
def exit_2_without_message_is_error():
    f, i, e, x = P.parse(2, ["SOLAST_EXIT 2", witness([])], archive([]))
    assert any("exit 2" in s and "without a message" in s for s in e) and "EXIT_CODE_2" not in e and not x, (e, x)


@test
def internal_error_is_fail():
    f, i, e, x = P.parse(3, ["SolAST internal error: Maximum call stack size exceeded", "SOLAST_EXIT 3"], None)
    assert any("SolAST internal error: Maximum call stack" in s for s in x) and "EXIT_CODE_3" not in e, (x, e)
    f, i, e, x = P.parse(3, ["SOLAST_EXIT 3"], None)
    assert any("exit 3" in s and "without a message" in s for s in x), x


@test
def caught_detector_crash_is_fail():
    # upstream catches a detector exception (scan.ts: ruleId scan-error, severity error), prints it on stderr as
    # "error: <file>: Detector run failed: ..." (cli.ts) and exits 3: that line explains the exit, but exit 3 is a fail
    log = ["SOLAST_IMPORTS 0", "error: /sb/x.sol: Detector run failed: Cannot read properties of undefined", "SOLAST_EXIT 3", witness([])]
    f, i, e, x = P.parse(3, log, archive([]))
    assert any("Detector run failed" in s for s in x), x
    assert "EXIT_CODE_3" not in e and not any("Detector run failed" in s for s in e), e


@test
def node_stack_trace_is_fail():
    log = ["/app/dist/scan.js:120", "    throw new Error('boom');", "    ^", "", "Error: boom",
           "    at scanFiles (/app/dist/scan.js:120:11)", "    at node:internal/main/run_main_module:28:49",
           "Node.js v20.20.2", "SOLAST_EXIT 1", witness([])]
    f, i, e, x = P.parse(1, log, archive([]))
    assert any("crashed" in s and "boom" in s for s in x), x


@test
def deadline_is_error():
    f, i, e, x = P.parse(124, ["SOLAST_IMPORTS 0", "SOLAST_EXIT 124"], archive(None))
    assert any("stopped at the timeout" in s for s in e) and "EXIT_CODE_124" not in e and not x, (e, x)


@test
def docker_timeout_is_fail_only():
    f, i, e, x = P.parse(None, ["SOLAST_IMPORTS 0"], None)
    assert "DOCKER_TIMEOUT" in x and not e, (x, e)


@test
def exit_0_with_findings_fails():
    f, i, e, x = P.parse(0, ["SOLAST_EXIT 0", witness([nd()])], archive([nd()]))
    assert len(f) == 1 and any("exit 0 but 1 finding" in s for s in x), (f, x)


@test
def exit_1_without_findings_file_fails():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1"], archive(None))
    assert any("no findings file" in s for s in x), x
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([])], archive([]))
    assert any("exit 1 but no findings" in s for s in x), x
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1"], b"not a tar")
    assert any("no findings file" in s for s in x), x


@test
def malformed_line_is_fail_but_others_kept():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd(), "{not json", json.dumps({"finding_type": "classic-reentrancy"})])], archive([nd(), "{not json", json.dumps({"finding_type": "classic-reentrancy"})]))
    assert len(f) == 1 and any("malformed NDJSON line 2" in s for s in x) and any("malformed NDJSON line 3" in s for s in x), (f, x)


@test
def invalid_record_shapes_are_fails_and_others_kept():
    # valid JSON with the wrong shape: one structured fail per record, the valid records survive
    bad = ["null", "[]", '"text"', "42",
           nd(rule="a", severity=["high"]),                       # unhashable severity
           nd(rule=["b"]),                                        # unhashable rule id
           json.dumps({"finding_type": "c", "severity": "high", "source_location": "L3"}),   # location not an object
           json.dumps({"finding_type": "d", "severity": "high", "source_location": {}}),     # no line
           nd(rule="e", line=-1), nd(rule="f", line=0), nd(rule="g", line=1.8), nd(rule="h", line=True),
           nd(rule="i", line="16"), nd(rule="j", column=1.5), nd(rule="k", column=True), nd(rule="l", column="8"),
           nd(rule="m", severity=None), nd(rule="n", contract=["Vault"])]
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd()] + bad + [nd(rule="check-effects-interactions")])], archive([nd()] + bad + [nd(rule="check-effects-interactions")]))
    assert [d["name"] for d in f] == ["classic-reentrancy", "check-effects-interactions"], f
    for n in range(2, 2 + len(bad)):
        assert any(s.startswith(f"malformed NDJSON line {n}:") for s in x), (n, sorted(x))
    assert any("line 10:" in s and "line" in s.split(":", 1)[1] for s in x), sorted(x)   # the reason names the field
    assert not e, e


def witness(lines):
    """the SOLAST_REPORT line the wrapper writes for these NDJSON lines"""
    import hashlib
    body = ("\n".join(lines) + ("\n" if lines else "")).encode()
    return f"SOLAST_REPORT {body.count(10)} {hashlib.sha256(body).hexdigest()}"   # 10 = newline byte


@test
def report_witness_matching_is_clean():
    rows = [nd(), nd(rule="check-effects-interactions")]
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows))
    assert len(f) == 2 and not x, x
    f, i, e, x = P.parse(0, ["SOLAST_EXIT 0", witness([])], archive([]))
    assert not x, x


@test
def report_witness_mismatch_is_fail():
    rows = [nd(), nd(rule="check-effects-interactions")]
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows[:1]))   # one line lost in transit
    assert len(f) == 1 and any("findings.ndjson changed in transit" in s and "2 line(s)" in s for s in x), x
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive([rows[0], nd(rule="unsafe-tx-origin")]))  # same count, other bytes
    assert any("changed in transit" in s for s in x), x


@test
def report_witness_without_file_is_fail():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd()])], archive(None))
    assert any("no findings file" in s for s in x), x


@test
def unknown_rule_id_is_fail():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd(rule="brand-new-rule")])], archive([nd(rule="brand-new-rule")]))
    assert len(f) == 1 and f[0]["name"] == "brand-new-rule", f
    assert any("unknown SolAST rule id 'brand-new-rule'" in s for s in x), x


@test
def dedup_summary_is_info():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd(), json.dumps({"type": "dedup_summary", "dedup_summary": {"raw_count": 3, "unique_count": 1}})])], archive([nd(), json.dumps({"type": "dedup_summary", "dedup_summary": {"raw_count": 3, "unique_count": 1}})]))
    assert len(f) == 1 and any("dedup" in s for s in i) and not x, (f, i, x)


@test
def missing_exit_line_is_fail():
    f, i, e, x = P.parse(3, ["sh: 1: node: not found"], None)
    assert any("did not report" in s for s in x), x


@test
def node_missing_is_fail():
    f, i, e, x = P.parse(3, ["SOLAST_EXIT 127"], None)
    assert any("node" in s and "not found" in s for s in x) and "EXIT_CODE_3" not in e, (x, e)


@test
def exit_code_mismatch_is_fail():
    f, i, e, x = P.parse(0, ["SOLAST_EXIT 1", witness([nd()])], archive([nd()]))
    assert any("SOLAST_EXIT 1 but the container exited with 0" in s for s in x), x


@test
def unexpected_exit_is_fail():
    f, i, e, x = P.parse(4, ["SOLAST_EXIT 4", witness([])], archive([]))
    assert any("unexpected SolAST exit code 4" in s for s in x), x


@test
def filename_is_base_name_even_with_spaces():
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness([nd(path="/sb/Name With Space.sol")])], archive([nd(path="/sb/Name With Space.sol")]))
    assert f[0]["filename"] == "Name With Space.sol", f


@test
def exit_3_with_a_parse_error_message_is_fail():
    # exit 3 is SolAST's internal failure whatever the diagnostic says: never an input error alone
    f, i, e, x = P.parse(3, ["error: /sb/x.sol: could not parse: boom", "SOLAST_EXIT 3", witness([])], archive([]))
    assert any("could not parse" in s and "boom" in s for s in x), x
    assert not any("could not parse" in s for s in e), e


@test
def malformed_dedup_summary_is_fail():
    bad = [json.dumps({"type": "dedup_summary", "dedup_summary": None}), json.dumps({"type": "dedup_summary"}),
           json.dumps({"type": "dedup_summary", "dedup_summary": {"raw_count": "3"}})]
    for b in bad:
        rows = [nd(), b]
        f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows))
        assert len(f) == 1 and any("line 2" in s and "dedup summary" in s for s in x), (b, x)
    rows = [json.dumps({"type": "dedup_summary", "dedup_summary": None})]
    f, i, e, x = P.parse(0, ["SOLAST_EXIT 0", witness(rows)], archive(rows))   # must not pass as a clean result
    assert x, x


@test
def non_string_optional_fields_are_malformed():
    for row in (nd(message=5), nd(path=7), nd(message=["a"])):
        rows = [nd(rule="check-effects-interactions"), row]
        f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows))
        assert len(f) == 1 and any("malformed NDJSON line 2" in s for s in x), (row, x)


@test
def malformed_protocol_line_is_fail():
    rows = [nd()]
    for bad in ("SOLAST_REPORT invalid", "SOLAST_IMPORTS x", "SOLAST_EXIT one", "SOLAST_WHATEVER 1"):
        f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows), bad], archive(rows))
        assert any("protocol violation" in s and bad.split()[0] in s for s in x), (bad, x)


@test
def duplicate_witness_is_fail():
    rows = [nd()]
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows), witness(rows)], archive(rows))
    assert any("protocol violation" in s and "SOLAST_REPORT" in s and "twice" in s for s in x), x


@test
def report_without_witness_is_fail():
    # the wrapper writes SOLAST_REPORT whenever the report exists; a report without it is not a complete protocol
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1"], archive([nd()]))
    assert len(f) == 1 and any("SOLAST_REPORT" in s and "missing" in s for s in x), x
    f, i, e, x = P.parse(0, ["SOLAST_EXIT 0"], archive([]))
    assert any("SOLAST_REPORT" in s and "missing" in s for s in x), x
    f, i, e, x = P.parse(124, ["SOLAST_EXIT 124"], archive(None))   # no report, no witness: consistent
    assert not any("SOLAST_REPORT" in s for s in x), x


def summary(**counts):
    return json.dumps({"type": "dedup_summary", "dedup_summary": counts})


@test
def dedup_summary_with_wrong_meaning_is_fail():
    # SolAST's summary is {"raw_count": n, "unique_count": m} with 0 <= m <= n; anything else is not SolAST's record
    for bad in (summary(raw_count=7, unique_count=9), summary(raw_count=-1, unique_count=0),
                summary(raw_count=3, unique_count=1, x=0), summary(raw_count=3),
                summary(raw_count=1, unique_count=-1)):
        rows = [nd(), bad]
        f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows))
        assert len(f) == 1 and any("line 2" in s and "dedup summary" in s for s in x), (bad, x)
        assert not any("dedup" in s for s in i), i


@test
def duplicate_imports_line_is_fail():
    rows = [nd()]
    f, i, e, x = P.parse(1, ["SOLAST_IMPORTS 2", "SOLAST_IMPORTS 0", "SOLAST_EXIT 1", witness(rows)], archive(rows))
    assert any("protocol violation" in s and "SOLAST_IMPORTS" in s and "twice" in s for s in x), x
    f, i, e, x = P.parse(1, ["SOLAST_IMPORTS 0", "SOLAST_IMPORTS 0", "SOLAST_EXIT 1", witness(rows)], archive(rows))
    assert any("SOLAST_IMPORTS" in s and "twice" in s for s in x), x


@test
def non_utf8_record_is_one_fail_and_the_rest_is_kept():
    import hashlib
    bad = nd(line=17).encode().replace(b"State modification", b"State \xff modification")
    body = nd(line=16).encode() + b"\n" + bad + b"\n" + nd(line=18).encode() + b"\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo("output/findings.ndjson")
        info.size = len(body)
        t.addfile(info, io.BytesIO(body))
    log = ["SOLAST_EXIT 1", f"SOLAST_REPORT {body.count(10)} {hashlib.sha256(body).hexdigest()}"]
    f, i, e, x = P.parse(1, log, buf.getvalue())
    assert [g["line"] for g in f] == [16, 18], f
    assert sorted(x) == ["malformed NDJSON line 2: not UTF-8"], x


@test
def line_separator_inside_a_message_does_not_split_the_record():
    # JSON allows U+2028 unescaped in a string; only the newline byte ends an NDJSON record
    rows = [nd(message="MSG").replace("MSG", "first part" + chr(0x2028) + "second part")]   # the raw character, not its escape
    f, i, e, x = P.parse(1, ["SOLAST_EXIT 1", witness(rows)], archive(rows))
    assert len(f) == 1 and not x and "second part" in f[0]["message"], (f, x)


@test
def duplicate_records_stay_separate_findings():
    # SolAST runs without --dedup and repeats a rule at the same position; the parser drops nothing
    rows = [nd(), nd()]
    f, i, e, x = P.parse(1, ["SOLAST_IMPORTS 0", "SOLAST_EXIT 1", witness(rows)], archive(rows))
    assert len(f) == 2 and f[0] == f[1], f
    assert not (i or e or x), (i, e, x)


@test
def every_rule_id_parses_as_its_own_finding():
    assert len(P.FINDINGS) == 313, len(P.FINDINGS)
    for rule in sorted(P.FINDINGS):
        rows = [nd(rule=rule)]
        f, i, e, x = P.parse(1, ["SOLAST_IMPORTS 0", "SOLAST_EXIT 1", witness(rows)], archive(rows))
        assert not (e or x), (rule, e, x)
        assert len(f) == 1 and f[0]["name"] == rule and f[0]["line"] == 16 and f[0]["column"] == 9, (rule, f)
        assert f[0]["level"] in ("error", "warning", "note"), (rule, f[0])


@test
def complete_log_without_archive_is_fail():
    # the log says SolAST finished, but SmartBugs has no copy of /output: never a clean result
    for code in (0, 1):
        f, i, e, x = P.parse(code, ["SOLAST_IMPORTS 0", f"SOLAST_EXIT {code}"], None)
        assert not f and x and not e, (code, f, e, x)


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
