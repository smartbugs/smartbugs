#!/usr/bin/env python3
"""Unit tests for tests/integration/check.py (no Docker, no SmartBugs): a small results tree is built in a temp
folder and checked. Run: python3 tests/integration/test_check.py"""
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("check", os.path.join(HERE, "check.py"))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)

TESTS = []


def test(f):
    TESTS.append(f)
    return f


SOURCES = {"A.sol": "pragma solidity ^0.4.0;\ncontract A { function f() { msg.sender.call.value(1)(); } }\n",
           "B.sol": "pragma solidity ^0.4.0;\ncontract B {}\n"}
FINDINGS = {"A.sol": [{"name": "classic-reentrancy", "severity": "high", "level": "error", "line": 2, "column": 32,
                       "message": "m", "filename": "A.sol"}],
            "B.sol": []}
EXPECTED = {
    "runs": {"r": {"files": "contracts/edge/*.sol", "options": [], "count": 2}},
    "cases": {"contracts/edge/A.sol": {"require_lines": {"classic-reentrancy": [2]},
                                       "require_columns": {"classic-reentrancy": [[2, 32]]}, "errors": "none", "fails": "none"},
              "contracts/edge/B.sol": {"forbid": ["*"], "errors": "none", "fails": "none"}},
    "generic": []}


CLASSES = {"classic-reentrancy": "SWC-107, DASP-1"}   # as in the tool's findings.yaml; UNMAPPED has no class there
UNMAPPED = "amm-spot-oracle-manipulation"


def rule_for(name):
    """the SARIF rule SmartBugs writes: the classification of findings.yaml is part of the full description"""
    text = "d." + (f" Classification: {CLASSES[name]}." if name in CLASSES else "")
    return {"id": "solast_0_2_0_" + name.replace("-", "_"), "name": name, "fullDescription": {"text": text}}


def sarif_for(findings):
    rules = [rule_for(n) for n in sorted({f["name"] for f in findings})]
    return {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "SolAST", "rules": rules}}, "results": [{"ruleId": "solast_0_2_0_" + f["name"].replace("-", "_"), "level": f.get("level", "warning"),
                                   "locations": [{"physicalLocation": {"region": {"startLine": f["line"], "startColumn": f["column"]}}}]}
                                  for f in findings]}]}


def tree(expected=EXPECTED, record=True):
    """-> (here, res, sb): fixtures, expected.json, results of one run 'r' for A.sol and B.sol, provenance, manifest"""
    here = tempfile.mkdtemp()
    sb = os.path.join(here, "sb")
    os.makedirs(os.path.join(here, "contracts", "edge"))
    os.makedirs(sb)
    for name, src in SOURCES.items():
        open(os.path.join(here, "contracts", "edge", name), "w").write(src)
    json.dump(expected, open(os.path.join(here, "expected.json"), "w"))
    res = os.path.join(here, "results")
    for name, findings in FINDINGS.items():
        d = os.path.join(res, "solast-0.2.0", "r", name)
        os.makedirs(d)
        json.dump({"filename": os.path.join(here, "contracts", "edge", name), "tool": {"id": "solast-0.2.0"},
                   "result": {"exit_code": 1 if findings else 0, "duration": 1.0}},
                  open(os.path.join(d, "smartbugs.json"), "w"))
        json.dump({"findings": findings, "errors": [], "fails": [], "infos": []}, open(os.path.join(d, "result.json"), "w"))
        json.dump(sarif_for(findings), open(os.path.join(d, "result.sarif"), "w"))
    open(os.path.join(res, "PROVENANCE.txt"), "w").write(f"tests dir:          {here}\nSmartBugs dir:      {sb}\n")
    if record:
        C.record_inputs(here, res, sb)
    return here, res, sb


def failures(r):
    return [row for row in r["rows"] if row["integ"]]


@test
def valid_tree_passes():
    here, res, sb = tree()
    r = C.check(here, res, sb)
    assert r["n_total"] == 2 and r["n_integ_fail"] == 0 and r["n_detect_miss"] == 0, r["totals"]
    assert os.path.isfile(os.path.join(res, "INPUTS.sha256"))


@test
def changed_source_since_the_run_fails():
    here, res, sb = tree()
    open(os.path.join(here, "contracts", "edge", "A.sol"), "a").write("// changed after the run\n")
    r = C.check(here, res, sb)
    assert r["n_integ_fail"] == 1 and any("changed since the run" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def removed_input_and_result_fails():
    here, res, sb = tree()
    os.remove(os.path.join(here, "contracts", "edge", "B.sol"))
    shutil.rmtree(os.path.join(res, "solast-0.2.0", "r", "B.sol"))
    r = C.check(here, res, sb)
    problems = [p for row in failures(r) for p in row["integ"]]
    assert any("1 input(s), expected 2" in p for p in problems), problems
    assert any("recorded at run time" in p and "no longer" in p for p in problems), problems


@test
def unrecorded_input_fails():
    here, res, sb = tree()
    lines = open(os.path.join(res, "INPUTS.sha256")).read().splitlines()
    open(os.path.join(res, "INPUTS.sha256"), "w").write("\n".join(l for l in lines if "B.sol" not in l) + "\n")
    r = C.check(here, res, sb)
    assert any("not recorded at run time" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def missing_manifest_fails():
    here, res, sb = tree(record=False)
    r = C.check(here, res, sb)
    assert r["n_integ_fail"] >= 1 and any("INPUTS.sha256" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def empty_specification_fails():
    here, res, sb = tree(expected={"runs": {}, "cases": {}, "generic": []})
    r = C.check(here, res, sb)
    assert r["n_integ_fail"] >= 1 and any("no runs" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def empty_result_json_is_a_structured_failure():
    here, res, sb = tree()
    json.dump({}, open(os.path.join(res, "solast-0.2.0", "r", "A.sol", "result.json"), "w"))
    r = C.check(here, res, sb)   # must not raise
    assert any("result.json" in p and "findings" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def count_preserving_bogus_sarif_fails():
    here, res, sb = tree()
    bogus = sarif_for([{"name": "unsafe-tx-origin", "line": 7, "column": 1}])
    json.dump(bogus, open(os.path.join(res, "solast-0.2.0", "r", "A.sol", "result.sarif"), "w"))
    r = C.check(here, res, sb)
    assert any("SARIF results differ from the findings" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def wrong_run_count_in_specification_fails():
    exp = json.loads(json.dumps(EXPECTED))
    exp["runs"]["r"]["count"] = 3
    here, res, sb = tree(expected=exp)
    r = C.check(here, res, sb)
    assert any("2 input(s), expected 3" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def report_is_written():
    here, res, sb = tree()
    r = C.check(here, res, sb)
    assert r["report"].startswith("# Integration test report") and "| r | contracts/edge/A.sol | ✅ | ✅ |" in r["report"], r["report"]


@test
def empty_sarif_object_for_a_clean_result_fails():
    here, res, sb = tree()
    json.dump({}, open(os.path.join(res, "solast-0.2.0", "r", "B.sol", "result.sarif"), "w"))
    r = C.check(here, res, sb)
    assert any("result.sarif" in p and "runs" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def changed_result_level_in_sarif_fails():
    here, res, sb = tree()
    path = os.path.join(res, "solast-0.2.0", "r", "A.sol", "result.sarif")
    doc = json.load(open(path))
    doc["runs"][0]["results"][0]["level"] = "note"
    json.dump(doc, open(path, "w"))
    r = C.check(here, res, sb)
    assert any("level" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def wrong_column_in_result_json_fails():
    here, res, sb = tree()
    path = os.path.join(res, "solast-0.2.0", "r", "A.sol", "result.json")
    doc = json.load(open(path))
    doc["findings"][0]["column"] = 31
    json.dump(doc, open(path, "w"))
    r = C.check(here, res, sb)
    assert any("column" in p for row in failures(r) for p in row["integ"]), r["totals"]


def put(res, name, file, doc):
    json.dump(doc, open(os.path.join(res, "solast-0.2.0", "r", name, file), "w"))


@test
def null_sarif_result_is_an_integration_failure():
    here, res, sb = tree()
    doc = sarif_for(FINDINGS["A.sol"])
    doc["runs"][0]["results"] = [None]
    put(res, "A.sol", "result.sarif", doc)
    r = C.check(here, res, sb)   # must not raise
    assert any("result.sarif" in p for row in failures(r) for p in row["integ"]), r["totals"]


@test
def null_findings_in_result_json_fails():
    for findings in (None, [None], [{"name": 7}]):
        here, res, sb = tree()
        put(res, "A.sol", "result.json", {"findings": findings, "errors": [], "fails": [], "infos": []})
        r = C.check(here, res, sb)   # must not raise
        assert any("result.json" in p for row in failures(r) for p in row["integ"]), (findings, r["totals"])
    here, res, sb = tree()
    put(res, "B.sol", "result.json", {"findings": [], "errors": None, "fails": [], "infos": []})
    assert any("result.json" in p for row in failures(C.check(here, res, sb)) for p in row["integ"])


@test
def null_metadata_is_unreadable_not_a_crash():
    here, res, sb = tree()
    put(res, "A.sol", "smartbugs.json", None)
    r = C.check(here, res, sb)   # must not raise
    assert any("smartbugs.json" in p for row in failures(r) for p in row["integ"]), r["totals"]
    here, res, sb = tree()
    put(res, "A.sol", "smartbugs.json", {"filename": os.path.join(here, "contracts", "edge", "A.sol"), "result": None})
    assert failures(C.check(here, res, sb)), "a result without run metadata passed"


@test
def sarif_without_version_or_tool_fails():
    for drop in ("version", "tool"):
        here, res, sb = tree()
        doc = sarif_for([])
        if drop == "version":
            del doc["version"]
        else:
            del doc["runs"][0]["tool"]
        put(res, "B.sol", "result.sarif", doc)
        r = C.check(here, res, sb)
        assert any("result.sarif" in p for row in failures(r) for p in row["integ"]), (drop, r["totals"])


@test
def checker_error_writes_a_failure_report():
    here, res, sb = tree()
    open(os.path.join(here, "REPORT.md"), "w").write("**2 results, 0 integration failures, 0 detection deviations**\n")
    json.dump([], open(os.path.join(here, "expected.json"), "w"))
    assert C.run(here, res, sb) == 1
    text = open(os.path.join(here, "REPORT.md")).read()
    assert "CHECKER ERROR" in text and "0 integration failures" not in text, text


@test
def nested_malformed_structures_are_one_failed_row():
    # whatever shape a result has, it costs its own row and nothing else: the other rows stay in the report
    def sarif_with(key, value, where):
        doc = sarif_for(FINDINGS["A.sol"])
        res = doc["runs"][0]["results"][0]
        (res if where == "result" else res["locations"][0])[key] = value
        return doc
    bad_sarif = [sarif_with("physicalLocation", "x", "location"), sarif_with("physicalLocation", [1], "location"),
                 sarif_with("ruleId", None, "result"), sarif_with("ruleId", ["a"], "result")]
    two = [dict(FINDINGS["A.sol"][0]), dict(FINDINGS["A.sol"][0], line=None)]
    bad_json = [[dict(FINDINGS["A.sol"][0], line={})], [dict(FINDINGS["A.sol"][0], column=[1])], two]
    for kind, docs in (("result.sarif", bad_sarif), ("result.json", bad_json)):
        for doc in docs:
            here, res, sb = tree()
            if kind == "result.json":
                put(res, "A.sol", kind, {"findings": doc, "errors": [], "fails": [], "infos": []})
                put(res, "A.sol", "result.sarif", sarif_for([dict(f, line=2, column=32) for f in doc]))
            else:
                put(res, "A.sol", kind, doc)
            r = C.check(here, res, sb)   # must not raise
            rows = {row["label"]: row for row in r["rows"]}
            assert r["n_total"] == 2 and rows["contracts/edge/A.sol"]["integ"], (kind, doc, r["totals"])
            assert not rows["contracts/edge/B.sol"]["integ"], (kind, doc)


@test
def result_for_a_hex_file_fails():
    # a tool without a bytecode mode must get no task for a .hex file; a result folder for one is not an input of the run
    here, res, sb = tree()
    os.makedirs(os.path.join(res, "solast-0.2.0", "r", "X.hex"))
    put(res, "X.hex", "smartbugs.json", {"filename": os.path.join(here, "contracts", "edge", "X.hex"),
                                         "result": {"exit_code": 0, "duration": 1.0}})
    r = C.check(here, res, sb)
    assert any("not an input of this run" in p for row in failures(r) for p in row["integ"]), r["rows"]


def integ_of(r, label="contracts/edge/A.sol"):
    return [p for row in r["rows"] if row["label"] == label for p in row["integ"]]


@test
def result_of_another_tool_id_fails():
    # the alias solast must resolve to solast-0.2.0: every result names the tool it was produced by
    here, res, sb = tree()
    put(res, "A.sol", "smartbugs.json", {"filename": os.path.join(here, "contracts", "edge", "A.sol"),
                                         "tool": {"id": "solast"}, "result": {"exit_code": 1, "duration": 1.0}})
    r = C.check(here, res, sb)
    assert any("names tool 'solast'" in p for p in integ_of(r)), r["rows"]


@test
def missing_classification_in_sarif_fails():
    here, res, sb = tree()
    doc = sarif_for(FINDINGS["A.sol"])
    doc["runs"][0]["tool"]["driver"]["rules"][0]["fullDescription"]["text"] = "d."
    put(res, "A.sol", "result.sarif", doc)
    r = C.check(here, res, sb)
    assert any("classic-reentrancy" in p and "SWC-107, DASP-1" in p for p in integ_of(r)), r["rows"]


@test
def wrong_classification_in_sarif_fails():
    here, res, sb = tree()
    doc = sarif_for(FINDINGS["A.sol"])
    doc["runs"][0]["tool"]["driver"]["rules"][0]["fullDescription"]["text"] = "d. Classification: SWC-101, DASP-3."
    put(res, "A.sol", "result.sarif", doc)
    r = C.check(here, res, sb)
    assert any("classic-reentrancy" in p and "SWC-107, DASP-1" in p for p in integ_of(r)), r["rows"]


@test
def classification_on_an_unmapped_rule_fails():
    assert UNMAPPED not in C.load_classification()
    here, res, sb = tree()
    finding = dict(FINDINGS["A.sol"][0], name=UNMAPPED)
    put(res, "A.sol", "result.json", {"findings": [finding], "errors": [], "fails": [], "infos": []})
    doc = sarif_for([finding])
    put(res, "A.sol", "result.sarif", doc)
    r = C.check(here, res, sb)
    assert not any("lassification" in p for p in integ_of(r)), r["rows"]   # no class in the map, none in the SARIF
    doc["runs"][0]["tool"]["driver"]["rules"][0]["fullDescription"]["text"] = "d. Classification: SWC-107, DASP-1."
    put(res, "A.sol", "result.sarif", doc)
    r = C.check(here, res, sb)
    assert any(UNMAPPED in p and "lassification" in p for p in integ_of(r)), r["rows"]


@test
def sarif_result_without_rule_entry_fails():
    here, res, sb = tree()
    doc = sarif_for(FINDINGS["A.sol"])
    doc["runs"][0]["tool"]["driver"]["rules"] = []
    put(res, "A.sol", "result.sarif", doc)
    r = C.check(here, res, sb)
    assert any("no rule entry" in p for p in integ_of(r)), r["rows"]


@test
def classes_are_read_from_findings_yaml():
    classes = C.load_classification()
    assert len(classes) == 93 and classes["classic-reentrancy"] == "SWC-107, DASP-1", len(classes)


@test
def fixtures_inside_the_smartbugs_checkout_keep_their_own_keys():
    # inside SmartBugs the tests folder lies under the SmartBugs directory: a fixture is still a fixture
    # (key relative to the tests folder), only other files of the checkout are "SB:" inputs
    sb = os.path.join(os.sep, "x", "smartbugs")
    here = os.path.join(sb, "tools", "solast-0.2.0", "tests", "integration")
    assert C.key(os.path.join(here, "contracts", "v08", "Clean.sol"), here, sb) == os.path.join("contracts", "v08", "Clean.sol")
    assert C.key(os.path.join(sb, "samples", "0.8.24", "MyToken.sol"), here, sb) == "SB:" + os.path.join("samples", "0.8.24", "MyToken.sol")
    assert C.path_of(os.path.join("contracts", "v08", "Clean.sol"), here, sb) == os.path.join(here, "contracts", "v08", "Clean.sol")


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
