#!/usr/bin/env python3
"""Compares the SmartBugs results in tests/integration/results/ with expected.json.

1. Manifest: the input files of every run are enumerated from the patterns in expected.json
   (independently of the results). Every input must have exactly one result per tool, and no
   result may exist for a file that is not an input of the run (stale or foreign results).
   A case with "no_task" turns this around: the file is passed to SmartBugs, but must not get
   a result (plain .hex files, for which the tools have no mode).
2. Two kinds of checks per case and tool:
   integration  must pass (a failure is a bug in the integration): expected errors/fails/infos,
                result.json and result.sarif present, SARIF results = findings, no unexpected
                fails; for "generic" runs every input must finish without errors and fails.
                For every result, without an entry in expected.json:
                - task: the entrypoint SmartBugs recorded is exactly the tool's script with the
                  file, the run's --timeout and --main and this tool's EVMLiSA options; image,
                  parser path and parser version; a nonzero exit code never comes with a result
                  that has neither errors nor fails
                - metadata: every SARIF rule carries the classification, severity and short
                  description of this tool's findings.yaml
                - positions: a runtime finding has a pc whose opcode is a sink of its checker,
                  and its SARIF region is line 1, column 1+2*pc (the opcode's first hex digit);
                  a Solidity finding has its contract and no address, line, column or region
   detection    ground truth (a miss is EVMLiSA's behaviour, reported but not a test failure);
                require_addresses checks single pcs, not only finding names
Writes REPORT.md; exit code 1 if an integration check fails.
Environment: SB = SmartBugs directory (for "SB:" patterns); default: the SmartBugs checkout
these tests live in (tools/evmlisa/tests), or smartbugs-test next to the integration repository.
Inputs and results are matched by paths relative to the base directories that were recorded in
results/PROVENANCE.txt at run time, so archived results can be checked from another checkout.
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
# the folder with the two tool folders: smartbugs-tool/ in the integration repository, or
# SmartBugs' tools/ when the tests live inside SmartBugs (tools/evmlisa/tests/integration)
IN_SMARTBUGS = not os.path.isdir(os.path.join(REPO, "smartbugs-tool"))
TOOLS_DIR = os.path.dirname(REPO) if IN_SMARTBUGS else os.path.join(REPO, "smartbugs-tool")
RES = os.path.join(HERE, "results")
SB = os.environ.get("SB") or os.path.normpath(
    os.path.dirname(TOOLS_DIR) if IN_SMARTBUGS else os.path.join(REPO, "..", "smartbugs-test"))
TOOLS = ["evmlisa", "evmlisa-conservative"]
CONTRACT_LINE = re.compile(r"^EVMLISA_CONTRACT (\S+) exit=")
INPUT_SUFFIXES = (".sol", ".hex")

# what every task of the two tools must look like (tests/integration/test_load.py pins the same
# values on the tool folders; here they are checked on what SmartBugs recorded per task)
IMAGE = "smartbugs/evmlisa:44ae6dd"
OPTIONS = {"evmlisa": "--stack-size 40 --stack-set-size 10",
           "evmlisa-conservative": "--link-unsound-jumps-to-all-jumpdest"}
PARSER_PATH = {"evmlisa": "parser.py", "evmlisa-conservative": "../evmlisa/parser.py"}
DEFAULT_TIMEOUT = "600"   # run_tests.sh passes --timeout 600 unless the run has its own
# SmartBugs' SARIF value for the severity words of findings.yaml (sb/sarif.py)
SECURITY_SEVERITY = {"low": "2.0", "medium": "5.5", "high": "8.0"}
# opcodes at which each checker reports (findings.yaml, "method"): the pc of a finding must hold one
JUMPI, RANDOMNESS_SINKS = {"57": "JUMPI"}, {"56": "JUMP", "57": "JUMPI", "55": "SSTORE", "20": "SHA3", "f3": "RETURN"}
SINKS = {"Reentrancy": {"55": "SSTORE"}, "Tx.Origin": JUMPI, "Tx.Origin (possible)": JUMPI,
         "Randomness Dependency": RANDOMNESS_SINKS, "Randomness Dependency (possible)": RANDOMNESS_SINKS}


def findings_metadata(tool):
    """{finding name: {key: value}} from the tool's findings.yaml. The file has only
    top-level names with one level of "key: value" lines, so no YAML library is needed here."""
    meta, name = {}, None
    with open(os.path.join(TOOLS_DIR, tool, "findings.yaml")) as f:
        for line in f:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line[0].isspace():
                name = line.strip().rstrip(":")
                meta[name] = {}
            elif name and ": " in line:
                k, v = line.strip().split(": ", 1)
                meta[name][k] = v
    return meta


METADATA = {tool: findings_metadata(tool) for tool in TOOLS}
with open(os.path.join(TOOLS_DIR, "evmlisa", "parser.py")) as _f:
    PARSER_VERSION = re.search(r'^VERSION = "(.*)"$', _f.read(), re.M)[1]


def recorded_bases():
    """(tests dir, SmartBugs dir) as recorded in results/PROVENANCE.txt by run_tests.sh."""
    here, sb = HERE, SB
    try:
        for line in open(os.path.join(RES, "PROVENANCE.txt")):
            if line.startswith("tests dir:"):
                here = line.split(":", 1)[1].strip()
            elif line.startswith("SmartBugs dir:"):
                sb = line.split(":", 1)[1].strip()
    except OSError:
        pass
    return here, sb


def key(path, here, sb):
    """'SB:<path relative to SmartBugs>' or '<path relative to tests/integration>'."""
    # the tests folder first: inside SmartBugs it is a subfolder of the SmartBugs directory
    if path.startswith(here + os.sep):
        return os.path.relpath(path, here)
    if path.startswith(sb + os.sep):
        return "SB:" + os.path.relpath(path, sb)
    return path


def inputs_of(run):
    """Keys of the files a run analyses, from its patterns (like run_tests.sh)."""
    files = set()
    for p in run["files"].split():
        base = SB if p.startswith("SB:") else HERE
        pattern = os.path.join(base, p[3:] if p.startswith("SB:") else p)
        files.update(key(f, HERE, SB) for f in glob.glob(pattern)
                     if f.endswith(INPUT_SUFFIXES) and os.path.isfile(f))
    return files


def index_results(tool, runid, here, sb):
    """{input key: [result folder]} from the smartbugs.json of every result folder."""
    idx, broken = {}, []
    folder = os.path.join(RES, tool, runid)
    for d in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            meta = json.load(open(os.path.join(folder, d, "smartbugs.json")))
            idx.setdefault(key(meta["filename"], here, sb), []).append(os.path.join(folder, d))
        except (OSError, ValueError, KeyError):
            broken.append(d)
    return idx, broken


def finding_set(folder):
    try:
        r = json.load(open(os.path.join(folder, "result.json")))
        return sorted(json.dumps({k: f.get(k) for k in ("name", "address", "message", "contract")}, sort_keys=True)
                      for f in r.get("findings", []))
    except (OSError, ValueError):
        return None


def check_list(actual, spec, label, problems):
    """spec 'none' -> actual must be empty; list -> every substring must occur."""
    if spec is None:
        return
    if spec == "none":
        if actual:
            problems.append(f"{label} expected none, got {sorted(actual)}")
        return
    for s in spec:
        if not any(s in a for a in actual):
            problems.append(f"{label} missing '{s}' (got {sorted(actual)})")


def check_task(tool, run, meta, result, integ):
    """Entrypoint, image and parser of the task as SmartBugs recorded them; exit code vs. result."""
    mode = meta["tool"]["mode"]
    options = run["options"]
    timeout = DEFAULT_TIMEOUT
    for i, o in enumerate(options[:-1]):
        if o == "--timeout":
            timeout = options[i + 1]
    main = "'1' " if "--main" in options else "'0' "
    expected = (f"'/sb/bin/do_{mode}.sh' '/sb/{os.path.basename(meta['filename'])}' '{timeout}' '/sb/bin' "
                f"{main if mode == 'solidity' else ''}'{OPTIONS[tool]}'")
    if meta["docker"].get("entrypoint") != expected:
        integ.append(f"entrypoint {meta['docker'].get('entrypoint')}, expected {expected}")
    if meta["docker"].get("image") != IMAGE:
        integ.append(f"image {meta['docker'].get('image')}, expected {IMAGE}")
    if meta["tool"].get("parser") != PARSER_PATH[tool]:
        integ.append(f"parser path {meta['tool'].get('parser')}, expected {PARSER_PATH[tool]}")
    parser = {"id": tool, "mode": mode, "version": PARSER_VERSION}
    if result.get("parser") != parser:
        integ.append(f"parsed by {result.get('parser')}, expected {parser}")
    # an execution that did not end normally must never look like a clean result
    exit_code = meta["result"].get("exit_code")
    if exit_code != 0 and not (result["errors"] or result["fails"]):
        integ.append(f"exit code {exit_code}, but neither an error nor a fail")


def check_sarif(tool, meta, findings, sarif, input_file, integ):
    """SARIF rules against this tool's findings.yaml, SARIF positions against the input file.
    Returns a note for the report (or "")."""
    driver = sarif["runs"][0]["tool"]["driver"]
    results = sarif["runs"][0]["results"]
    rules = {r["id"]: r for r in driver["rules"]}
    if sorted(r["name"] for r in rules.values()) != sorted({f["name"] for f in findings}):
        integ.append(f"SARIF rules {sorted(r['name'] for r in rules.values())} do not match the finding names")
    for r in rules.values():
        info = METADATA[tool].get(r["name"])
        if info is None:
            integ.append(f"SARIF rule '{r['name']}' is not in findings.yaml of {tool}")
            continue
        if f"Classification: {info['classification']}." not in r.get("fullDescription", {}).get("text", ""):
            integ.append(f"SARIF rule '{r['name']}' lacks the classification {info['classification']}")
        if r.get("properties", {}).get("security-severity") != SECURITY_SEVERITY[info["severity"]]:
            integ.append(f"SARIF rule '{r['name']}' has severity {r.get('properties')}, expected {info['severity']}")
        if r.get("shortDescription", {}).get("text") != info["descr_short"]:
            integ.append(f"SARIF rule '{r['name']}' has another short description than findings.yaml")

    runtime = meta["tool"]["mode"] == "runtime"
    raw = code = ""
    if runtime:
        # the code as the wrapper normalizes it: first line, no whitespace, no 0x/0X, lowercase
        with open(input_file) as f:
            raw = f.readline().rstrip("\r\n")
        code = "".join(raw.split()).lower()
        code = code[2:] if code.startswith("0x") else code
    prefixed = raw[:2].lower() == "0x"
    for f, r in zip(findings, results):   # SmartBugs writes one SARIF result per finding, in order
        if rules.get(r.get("ruleId"), {}).get("name") != f["name"]:
            integ.append(f"SARIF result with rule {r.get('ruleId')} for finding '{f['name']}'")
        location = r["locations"][0]
        region = location["physicalLocation"].get("region")
        if runtime:
            pc = f.get("address")
            if "contract" in f or not isinstance(pc, int):
                integ.append(f"runtime finding '{f['name']}' without address or with a contract")
                continue
            if region != {"startLine": 1, "startColumn": 1 + 2 * pc}:
                integ.append(f"SARIF region {region} for pc {pc}, expected line 1, column {1 + 2 * pc}")
                continue
            opcode = code[2 * pc:2 * pc + 2]
            if opcode not in SINKS[f["name"]]:
                integ.append(f"{f['name']} at pc {pc}: opcode 0x{opcode} there is not a sink of this checker")
            elif not prefixed and raw[2 * pc:2 * pc + 2].lower() != opcode:
                integ.append(f"SARIF column {1 + 2 * pc} does not point at opcode 0x{opcode} in the file")
        else:
            if "contract" not in f or any(k in f for k in ("address", "line", "column")):
                integ.append(f"Solidity finding '{f['name']}' without contract or with a position: {sorted(f)}")
                continue
            if region is not None:
                integ.append(f"SARIF region {region} for a Solidity finding (no source position is known)")
            if location.get("message", {}).get("text") != f"contract {f['contract']}":
                integ.append(f"SARIF location of '{f['name']}' does not name contract {f['contract']}")
    # a property of SmartBugs, not of the tool: it strips "0x" before the analysis but
    # computes the column for the original file, so the column is two characters early there
    return "0x-prefixed file: SmartBugs' SARIF columns are 2 early" if runtime and prefixed and findings else ""


def check_result(case, folder, tool, run, input_file):
    integ, detect = [], []
    try:
        result = json.load(open(os.path.join(folder, "result.json")))
        log = open(os.path.join(folder, "result.log")).read().splitlines()
        meta = json.load(open(os.path.join(folder, "smartbugs.json")))
    except (OSError, ValueError):
        return ["result.json / result.log / smartbugs.json missing or unreadable"], detect, "", ""
    note = ""
    try:
        sarif = json.load(open(os.path.join(folder, "result.sarif")))
        n_sarif = sum(len(r.get("results", [])) for r in sarif.get("runs", []))
        if n_sarif != len(result.get("findings", [])):
            integ.append(f"SARIF has {n_sarif} results, result.json {len(result.get('findings', []))} findings")
        else:
            try:
                note = check_sarif(tool, meta, result.get("findings", []), sarif, input_file, integ)
            except (KeyError, IndexError, TypeError, AttributeError, OSError) as e:
                integ.append(f"result.sarif has an unexpected structure ({type(e).__name__}: {e})")
    except (OSError, ValueError):
        integ.append("result.sarif missing or unreadable")
    try:
        check_task(tool, run, meta, result, integ)
    except (KeyError, TypeError) as e:
        integ.append(f"smartbugs.json has an unexpected structure ({type(e).__name__}: {e})")

    findings = result.get("findings", [])
    names = [f["name"] for f in findings]
    errors, fails, infos = set(result["errors"]), set(result["fails"]), set(result["infos"])

    # integration checks
    exit_code = meta.get("result", {}).get("exit_code")
    if "exit_code" in case and exit_code != case["exit_code"]:
        integ.append(f"exit code {exit_code}, expected {case['exit_code']}")
    if "max_seconds" in case and not (meta.get("result", {}).get("duration") or 1e9) < case["max_seconds"]:
        integ.append(f"took {meta.get('result', {}).get('duration')} s, expected less than {case['max_seconds']}")
    check_list(errors, case.get("errors"), "errors", integ)
    check_list(fails, case.get("fails", "none"), "fails", integ)
    check_list(infos, case.get("infos"), "infos", integ)
    for s in case.get("absent_infos", []):
        if any(s in i for i in infos):
            integ.append(f"info about '{s}' should not occur")
    if "analysed_contracts" in case:
        analysed = sorted(m[1] for line in log if (m := CONTRACT_LINE.match(line)))
        if analysed != sorted(case["analysed_contracts"]):
            integ.append(f"analysed contracts {analysed}, expected {case['analysed_contracts']}")
    if "findings_exactly" in case:
        # regression on EVMLiSA's output itself (the profile-difference case): must pass, unlike
        # the ground-truth checks below. {finding name: [pcs]}; {} = no finding at all
        got = sorted((f["name"], f.get("address")) for f in findings)
        want = sorted((n, pc) for n, pcs in case["findings_exactly"].items() for pc in pcs)
        if got != want:
            integ.append(f"findings {got}, expected exactly {want}")
    if "finding_contracts" in case:
        # attribution: findings (if any) must belong to these contracts; whether a finding exists
        # at all is a detection question (require/any_of)
        wrong = sorted({f.get("contract") for f in findings} - set(case["finding_contracts"]))
        if wrong:
            integ.append(f"findings attributed to contracts {wrong}, expected only {case['finding_contracts']}")

    # detection checks (ground truth)
    for n in case.get("require", []):
        if n not in names:
            detect.append(f"missed {n}")
    for n, pcs in case.get("require_addresses", {}).items():
        found = {f.get("address") for f in findings if f["name"] == n}
        missing = [pc for pc in pcs if pc not in found]
        if missing:
            detect.append(f"missed {n} at pc {', '.join(map(str, missing))}")
    if "any_of" in case and not any(n in names for n in case["any_of"]):
        detect.append(f"missed all of {case['any_of']}")
    for n in case.get("forbid", []):
        if n == "*" and names:
            detect.append(f"unexpected findings {sorted(set(names))}")
        elif n != "*" and n in names:
            detect.append(f"unexpected {n}")

    summary = ", ".join(f"{names.count(n)}× {n}" for n in sorted(set(names))) or "–"
    summary += f" ({note})" if note else ""
    duration = meta.get("result", {}).get("duration")
    return integ, detect, summary, f"{duration:.1f}" if duration else ""


def main():
    expected = json.load(open(os.path.join(HERE, "expected.json")))
    rows, n_integ_fail, n_detect_miss, n_total = [], 0, 0, 0

    def row(runid, label, tool, integ, detect, summary="", secs="", result=True):
        nonlocal n_integ_fail, n_detect_miss, n_total
        n_total += result   # rows of files that must not get a task are checks, not results
        n_integ_fail += bool(integ)
        n_detect_miss += bool(detect)
        rows.append(f"| {runid} | {label} | {tool} | {'✅' if not integ else '❌ ' + '; '.join(integ)} | "
                    f"{'✅' if not detect else '⚠️ ' + '; '.join(detect)} | {summary} | {secs} |")

    rec_here, rec_sb = recorded_bases()
    indexes = {}
    for runid, run in expected["runs"].items():
        for tool in run.get("tools", TOOLS):
            indexes[(tool, runid)] = index_results(tool, runid, rec_here, rec_sb)

    for runid, run in expected["runs"].items():
        inputs = inputs_of(run)
        if not inputs:
            row(runid, "(manifest)", "-", [f"no input files match {run['files']}"], [])
            continue
        cases = {c["file"]: c for c in expected["cases"] if c["run"] == runid}
        for tool in run.get("tools", TOOLS):
            idx, broken = indexes[(tool, runid)]
            for d in broken:
                row(runid, d, tool, ["result folder without readable smartbugs.json"], [])
            for path in sorted(set(idx) - inputs):
                row(runid, path, tool, ["result for a file that is not an input of this run (stale?)"], [])
            for path in sorted(inputs):
                label = path[3:] if path.startswith("SB:") else os.path.basename(path)
                case = cases.get(os.path.basename(path))
                if case is None:
                    if not run.get("generic"):
                        row(runid, label, tool, ["input without expected case in expected.json"], [])
                        continue
                    case = {"errors": "none", "fails": "none"}
                if tool not in case.get("tools", TOOLS):
                    continue
                # expectations that hold for one tool only (the profile-difference case)
                case = {**case, **case.get("per_tool", {}).get(tool, {})}
                folders = idx.get(path, [])
                if case.get("no_task"):
                    integ = [f"{len(folders)} result(s), but this file must not get a task"] if folders else []
                    if not idx:
                        # without any result of this run and tool, "no result" would prove nothing
                        integ.append("the run has no results at all for this tool")
                    row(runid, label, tool, integ, [], "no task, as expected" if not folders else "", result=False)
                    continue
                if len(folders) != 1:
                    row(runid, label, tool, [f"{len(folders)} results for this input (expected 1)"], [])
                    continue
                input_file = os.path.join(SB, path[3:]) if path.startswith("SB:") else os.path.join(HERE, path)
                integ, detect, summary, secs = check_result(case, folders[0], tool, run, input_file)
                if case.get("findings_differ_between_tools"):
                    other = [f for t in TOOLS if t != tool
                             for f in indexes.get((t, runid), ({}, []))[0].get(path, [])]
                    if len(other) != 1 or finding_set(other[0]) == finding_set(folders[0]):
                        integ.append("findings do not differ from the other tool's (same options in both tools?)")
                if "same_findings_as" in case:
                    ref_run, ref_file = case["same_findings_as"].split("/", 1)
                    ref = [f for k, fs in indexes.get((tool, ref_run), ({}, []))[0].items()
                           if os.path.basename(k) == ref_file for f in fs]
                    if len(ref) != 1 or finding_set(ref[0]) != finding_set(folders[0]):
                        integ.append(f"findings differ from {case['same_findings_as']} (same bytes)")
                row(runid, label, tool, integ, detect, summary, secs)
        for name in sorted(set(cases) - {os.path.basename(p) for p in inputs}):
            row(runid, name, "-", ["case in expected.json without input file"], [])

    prov = os.path.join(RES, "PROVENANCE.txt")
    prov_lines = ["```", *open(prov).read().splitlines(), "```", ""] if os.path.isfile(prov) else []
    lines = [
        "# Integration test report",
        "",
        "Generated by `check.py` from `results/` and `expected.json` (inputs enumerated independently of the results).",
        "",
        *prov_lines,
        f"- results checked: {n_total}",
        f"- integration checks failed: **{n_integ_fail}** (must be 0)",
        f"- detection deviations (EVMLiSA behaviour vs. ground truth): **{n_detect_miss}**",
        "",
        "| Run | File | Tool | Integration | Detection | Findings | Time (s) |",
        "|---|---|---|---|---|---|---|",
    ] + rows
    with open(os.path.join(HERE, "REPORT.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[: 8 + len(prov_lines)]))
    sys.exit(1 if n_integ_fail else 0)


if __name__ == "__main__":
    main()
