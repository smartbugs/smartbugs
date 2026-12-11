#!/usr/bin/env python3
"""Compares the SmartBugs results in tests/integration/results/ with expected.json.

1. Manifest: the input files of every run are enumerated from the patterns in expected.json
   (independently of the results) and must number "count"; every input must have exactly one result,
   and no result may exist for a file that is not an input of the run (stale or foreign results).
   results/INPUTS.sha256, written by `check.py --record-inputs` right after the runs, records the
   sha256 of every input: an input changed, added or removed since the run is a failure, so archived
   results cannot pass against other sources.
2. Two kinds of checks per case:
   integration  must pass (a failure is a bug in the integration): expected errors/fails/infos,
                result.json and result.sarif present and well-formed (a run with a results list, also for
                zero findings), SARIF results = findings (rule, line and level, not only the count), exit code consistent (0 <=> no findings, 1 <=> findings, other
                codes only when expected.json names them), no unexpected fails; for "generic" runs every
                input must finish without errors and fails; require_columns: a finding of the rule at the
                line carries the one-based column in result.json and as SARIF startColumn; every result
                names the tool solast-0.2.0 in smartbugs.json (also when the run used the alias solast);
                every SARIF rule carries the classification of the tool's findings.yaml in its full
                description, and none if the rule has none there; every SARIF result has its rule entry
   detection    ground truth (a miss or a surplus is SolAST's behaviour, reported but not a test failure);
                require_lines checks lines, not only rule ids
Writes REPORT.md; exit code 1 if an integration check fails.
Environment: SB = SmartBugs directory (for "SB:" patterns); default: smartbugs-test next to the integration
repository, or the SmartBugs checkout these tests live in (tools/solast-0.2.0/tests/integration).
Inputs and results are matched by paths relative to the base directories that were recorded in
results/PROVENANCE.txt at run time, so archived results can be checked from another checkout.
Unit tests: tests/integration/test_check.py (check() and record_inputs() take the directories as arguments).
"""
import glob
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
# the tool folder: smartbugs-tool/solast-0.2.0 in the integration repository, or tools/solast-0.2.0 itself when
# the tests live inside SmartBugs (tools/solast-0.2.0/tests/integration)
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "smartbugs-tool", "solast-0.2.0") if os.path.isdir(os.path.join(ROOT, "smartbugs-tool")) else ROOT
IN_REPO = os.path.isdir(os.path.join(ROOT, "smartbugs-tool"))
# SmartBugs: the test copy next to the integration repository, or the checkout the tool folder is part of
SB = os.environ.get("SB", os.path.normpath(os.path.join(ROOT, "..", "smartbugs-test") if IN_REPO else os.path.join(ROOT, "..", "..")))
TOOLS = ["solast-0.2.0"]
FINDINGS_YAML = os.path.join(TOOL, "findings.yaml")
INPUT_SUFFIXES = (".sol",)
MANIFEST = "INPUTS.sha256"


def recorded_bases(res, here, sb):
    """(tests dir, SmartBugs dir) as recorded in results/PROVENANCE.txt by run_tests.sh."""
    try:
        for line in open(os.path.join(res, "PROVENANCE.txt")):
            if line.startswith("tests dir:"):
                here = line.split(":", 1)[1].strip()
            elif line.startswith("SmartBugs dir:"):
                sb = line.split(":", 1)[1].strip()
    except OSError:
        pass
    return here, sb


def key(path, here, sb):
    """'SB:<path relative to SmartBugs>' or '<path relative to tests/integration>'."""
    # the tests folder first: inside SmartBugs (tools/solast-0.2.0/tests) it lies under the SmartBugs directory
    if path.startswith(here + os.sep):
        return os.path.relpath(path, here)
    if path.startswith(sb + os.sep):
        return "SB:" + os.path.relpath(path, sb)
    return path


def path_of(k, here, sb):
    return os.path.join(sb, k[3:]) if k.startswith("SB:") else os.path.join(here, k)


def inputs_of(run, here, sb):
    """Keys of the files a run analyses, from its patterns (like run_tests.sh)."""
    files = set()
    for p in run["files"].split():
        pattern = path_of(p, here, sb)
        files.update(key(f, here, sb) for f in glob.glob(pattern)
                     if f.endswith(INPUT_SUFFIXES) and os.path.isfile(f))
    return files


def sha256_of(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def record_inputs(here, res, sb):
    """Writes results/INPUTS.sha256: '<sha256>  <key>' for every input of every run in expected.json."""
    expected = json.load(open(os.path.join(here, "expected.json")))
    lines = []
    for run in expected["runs"].values():
        for k in sorted(inputs_of(run, here, sb)):
            lines.append(f"{sha256_of(path_of(k, here, sb))}  {k}")
    os.makedirs(res, exist_ok=True)
    with open(os.path.join(res, MANIFEST), "w") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))
    return len(lines)


def recorded_inputs(res):
    """{key: sha256} from results/INPUTS.sha256, or None if there is no manifest."""
    path = os.path.join(res, MANIFEST)
    if not os.path.isfile(path):
        return None
    out = {}
    for line in open(path):
        if line.strip():
            digest, k = line.rstrip("\n").split("  ", 1)
            out[k] = digest
    return out


def index_results(res, tool, runid, here, sb):
    """{input key: [result folder]} from the smartbugs.json of every result folder."""
    idx, broken = {}, []
    folder = os.path.join(res, tool, runid)
    for d in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        try:
            meta = json.load(open(os.path.join(folder, d, "smartbugs.json")))
            idx.setdefault(key(meta["filename"], here, sb), []).append(os.path.join(folder, d))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            broken.append(d)
    return idx, broken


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


def exit_code_consistent(folder, findings, errors, expected):
    """0 <=> no findings, 1 <=> findings; other codes only when expected.json names them."""
    try:
        code = json.load(open(os.path.join(folder, "smartbugs.json")))["result"]["exit_code"]
    except (OSError, ValueError, KeyError, TypeError):
        return "smartbugs.json unreadable"
    want = expected.get("exit_code")
    if want is not None:
        return None if code == want else f"exit code {code}, expected {want}"
    if code == 0 and findings:
        return f"exit 0 with {len(findings)} findings"
    if code == 1 and not findings:
        return "exit 1 without findings"
    if code not in (0, 1):
        return f"unexpected exit code {code}"
    return None


def sarif_locations(folder, integ):
    """[(rule id, startLine, startColumn, level)] of every SARIF result; None if the file is unusable: no version
    2.1.0, no run with a named tool and a results list (SmartBugs writes one run with a possibly empty results list;
    `{}` is not a clean SARIF), or a result that is not an object with a list of locations. These are the fields the
    comparison needs, not a validation against the SARIF schema."""
    try:
        sarif = json.load(open(os.path.join(folder, "result.sarif")))
    except (OSError, ValueError):
        integ.append("result.sarif missing or unreadable")
        return None
    runs = sarif.get("runs") if isinstance(sarif, dict) else None
    if not isinstance(runs, list) or not runs or not all(isinstance(r, dict) and isinstance(r.get("results"), list) for r in runs):
        integ.append("result.sarif without runs/results (not a SARIF log, even for zero findings)")
        return None
    if sarif.get("version") != "2.1.0" or not all(
            isinstance(r.get("tool"), dict) and isinstance(r["tool"].get("driver"), dict)
            and isinstance(r["tool"]["driver"].get("name"), str) for r in runs):
        integ.append("result.sarif without version 2.1.0 or without a named tool")
        return None
    out = []
    for r in runs:
        for x in r["results"]:
            locations = x.get("locations", []) if isinstance(x, dict) else None
            if not isinstance(locations, list) or not all(isinstance(loc, dict) for loc in locations):
                integ.append("result.sarif with a result of the wrong shape (not an object with a list of locations)")
                return None
            region = (locations[0].get("physicalLocation") or {}).get("region") or {} if locations else {}
            if not isinstance(region, dict):
                integ.append("result.sarif with a result of the wrong shape (region is not an object)")
                return None
            out.append((x.get("ruleId", ""), region.get("startLine"), region.get("startColumn"), x.get("level")))
    return out


def load_classification(path=FINDINGS_YAML):
    """{rule id: classification string} from the tool's findings.yaml, which SmartBugs reads for the SARIF rules.
    The file is generated in a fixed form ("<rule id>:" at the line start, then "    classification: <text>" for a
    classified rule), so it is read line by line and this script needs no YAML library."""
    classes, rule = {}, None
    for line in open(path, encoding="utf-8"):
        if line[:1] not in (" ", "#", "\n", "") and line.rstrip().endswith(":"):
            rule = line.rstrip()[:-1]
        elif rule and line.startswith("    classification: "):
            classes[rule] = line[len("    classification: "):].strip()
    return classes


def classification_problems(sarif, classes):
    """Problems with the metadata SmartBugs takes from findings.yaml into the SARIF rules: a mapped rule must carry
    'Classification: <class>.' in its full description, an unmapped rule no classification, and every result must
    have its rule entry. sarif: a log that sarif_locations() accepted."""
    problems = []
    for run in sarif["runs"]:
        rules = run["tool"]["driver"].get("rules")
        rules = [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []
        for r in rules:
            name = r.get("name")
            full = r.get("fullDescription")
            text = full.get("text") if isinstance(full, dict) else ""
            text = text if isinstance(text, str) else ""
            want = classes.get(name) if isinstance(name, str) else None
            if want and f"Classification: {want}." not in text:
                problems.append(f"SARIF rule {name}: classification '{want}' not in the description")
            elif not want and "Classification:" in text:
                problems.append(f"SARIF rule {name}: a classification in the description, none in findings.yaml")
        known = {r.get("id") for r in rules}
        missing = sorted({x.get("ruleId", "") for x in run["results"] if x.get("ruleId") not in known})
        if missing:
            problems.append(f"SARIF results with no rule entry: {', '.join(map(str, missing))}"[:200])
    return problems


def strings(value):
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def check_result(case, folder):
    integ, detect = [], []
    try:
        result = json.load(open(os.path.join(folder, "result.json")))
        meta = json.load(open(os.path.join(folder, "smartbugs.json")))
    except (OSError, ValueError):
        return ["result.json / smartbugs.json missing or unreadable"], detect, "", ""
    if not isinstance(result, dict) or any(k not in result for k in ("findings", "errors", "fails", "infos")):
        return ["result.json without findings/errors/fails/infos"], detect, "", ""
    if not isinstance(meta, dict) or not isinstance(meta.get("result"), dict):
        return ["smartbugs.json without the run's result metadata"], detect, "", ""
    findings = result["findings"]
    if not isinstance(findings, list) or not all(isinstance(f, dict) and isinstance(f.get("name"), str) for f in findings):
        return ["result.json: findings is not a list of findings with a name"], detect, "", ""
    if not all(strings(result[k]) for k in ("errors", "fails", "infos")):
        return ["result.json: errors/fails/infos are not lists of strings"], detect, "", ""
    names = [f["name"] for f in findings]
    errors, fails, infos = set(result["errors"]), set(result["fails"]), set(result["infos"])
    tool_id = meta["tool"].get("id") if isinstance(meta.get("tool"), dict) else None
    if tool_id != TOOLS[0]:
        integ.append(f"smartbugs.json names tool '{tool_id}', expected {TOOLS[0]}")

    # SARIF = findings: same multiset of (rule, line, level), not only the same count
    locs = sarif_locations(folder, integ)
    if locs is not None:
        want = sorted((f["name"].replace("-", "_").replace(".", "_"), f.get("line"), f.get("level")) for f in findings)
        prefix = TOOLS[0].replace("-", "_").replace(".", "_") + "_"   # SmartBugs' rule id: <tool>_<rule>, '-' and '.' as '_'
        got = sorted((rid[len(prefix):] if rid.startswith(prefix) else rid, ln, lv) for rid, ln, _, lv in locs)
        if len(locs) != len(findings):
            integ.append(f"SARIF has {len(locs)} results, result.json {len(findings)} findings")
        elif want != got:
            integ.append("SARIF results differ from the findings (rule, line or level)")
        integ.extend(classification_problems(json.load(open(os.path.join(folder, "result.sarif"))), load_classification()))

    # integration checks
    check_list(errors, case.get("errors"), "errors", integ)
    check_list(fails, case.get("fails", "none"), "fails", integ)
    check_list(infos, case.get("infos"), "infos", integ)
    problem = exit_code_consistent(folder, findings, errors, case)
    if problem:
        integ.append(problem)
    for n, coords in case.get("require_columns", {}).items():
        for line, column in coords:
            at_line = [f for f in findings if f["name"] == n and f.get("line") == line]
            if not at_line:
                continue   # a missed finding is a detection deviation (require_lines), not a coordinate bug
            got_cols = sorted({f.get("column") for f in at_line})
            if got_cols != [column]:
                integ.append(f"{n} line {line}: column {got_cols}, expected {column}")
            # SmartBugs' rule id is <tool>_<rule> with '-' and '.' as '_'
            if locs is not None and not any(rid.endswith(n.replace("-", "_")) and ln == line and col == column
                                            for rid, ln, col, _ in locs):
                integ.append(f"{n} line {line}: no SARIF result with startColumn {column}")

    # detection checks (ground truth)
    for n in case.get("require", []):
        if n not in names:
            detect.append(f"missed {n}")
    for n, lines in case.get("require_lines", {}).items():
        found = {f.get("line") for f in findings if f["name"] == n}
        missing = [ln for ln in lines if ln not in found]
        if missing:
            detect.append(f"missed {n} at line {', '.join(map(str, missing))}")
    for n in case.get("forbid", []):
        if n == "*" and names:
            detect.append(f"unexpected findings {sorted(set(names))}")
        elif n != "*" and n in names:
            detect.append(f"unexpected {n}")

    summary = ", ".join(f"{names.count(n)}× {n}" for n in sorted(set(names))) or "–"
    if len(summary) > 120:
        summary = f"{len(findings)} findings, {len(set(names))} rules"
    duration = meta["result"].get("duration")
    return integ, detect, summary, f"{duration:.1f}" if isinstance(duration, (int, float)) and duration else ""


def check(here, res, sb):
    """Checks results in res against here/expected.json -> dict(rows, totals, n_total, n_integ_fail,
    n_detect_miss, report). rows: {runid, label, integ: [problems], detect: [deviations], summary, secs}."""
    expected = json.load(open(os.path.join(here, "expected.json")))
    cases = expected["cases"]           # {input key: case}
    generic = set(expected.get("generic", []))
    rows = []
    used_cases = set()

    def row(runid, label, integ, detect, summary="", secs=""):
        rows.append({"runid": runid, "label": label, "integ": integ, "detect": detect, "summary": summary, "secs": secs})

    rec_here, rec_sb = recorded_bases(res, here, sb)
    recorded = recorded_inputs(res)
    if not expected["runs"]:
        row("-", "(specification)", ["no runs in expected.json"], [])
    if recorded is None:
        row("-", "(manifest)", [f"no {MANIFEST} in results/ (written by check.py --record-inputs after the runs)"], [])
    seen = set()
    for runid, run in expected["runs"].items():
        inputs = inputs_of(run, here, sb)
        if not inputs:
            row(runid, "(manifest)", [f"no input files match {run['files']}"], [])
            continue
        if "count" in run and len(inputs) != run["count"]:
            row(runid, "(manifest)", [f"{len(inputs)} input(s), expected {run['count']}"], [])
        for tool in TOOLS:
            idx, broken = index_results(res, tool, runid, rec_here, rec_sb)
            for d in broken:
                row(runid, d, ["result folder without readable smartbugs.json"], [])
            for path in sorted(set(idx) - inputs):
                row(runid, path, ["result for a file that is not an input of this run (stale?)"], [])
            for path in sorted(inputs):
                seen.add(path)
                label = path[3:] if path.startswith("SB:") else path
                case = cases.get(path)
                if case is None:
                    if runid not in generic:
                        row(runid, label, ["input without expected case in expected.json"], [])
                        continue
                    case = {"errors": "none", "fails": "none"}
                else:
                    used_cases.add(path)
                folders = idx.get(path, [])
                if len(folders) != 1:
                    row(runid, label, [f"{len(folders)} results for this input (expected 1)"], [])
                    continue
                try:
                    integ, detect, summary, secs = check_result(case, folders[0])
                except Exception as exc:  # noqa: BLE001  a result of an unforeseen shape costs its own row only
                    integ, detect, summary, secs = [f"result of the wrong shape ({type(exc).__name__}: {exc})"[:160]], [], "", ""
                if recorded is not None:
                    if path not in recorded:
                        integ.append("input not recorded at run time (INPUTS.sha256)")
                    elif recorded[path] != sha256_of(path_of(path, here, sb)):
                        integ.append("input changed since the run (sha256 differs from INPUTS.sha256)")
                row(runid, label, integ, detect, summary, secs)
    for path in sorted(set(recorded or {}) - seen):
        row("-", path, ["input recorded at run time (INPUTS.sha256) no longer exists or is no longer an input"], [])
    for path in sorted(set(cases) - used_cases):
        row("-", path, ["case in expected.json without input file"], [])

    n_total = len(rows)
    n_integ_fail = sum(1 for r in rows if r["integ"])
    n_detect_miss = sum(1 for r in rows if r["detect"])
    totals = f"{n_total} results, {n_integ_fail} integration failures, {n_detect_miss} detection deviations"
    prov = os.path.join(res, "PROVENANCE.txt")
    prov_lines = ["```", *open(prov).read().splitlines(), "```", ""] if os.path.isfile(prov) else []
    lines = [
        "# Integration test report",
        "",
        "Generated by `check.py` from `results/` and `expected.json` (inputs enumerated independently of the results,",
        "their sha256 compared with `results/INPUTS.sha256` recorded at run time).",
        "Integration failures must be 0; detection deviations are SolAST's behaviour against the ground truth.",
        "",
        *prov_lines,
        f"**{totals}**",
        "",
        "| Run | File | Integration | Detection | Findings | Time (s) |",
        "|---|---|---|---|---|---|",
    ] + [f"| {r['runid']} | {r['label']} | {'✅' if not r['integ'] else '❌ ' + '; '.join(r['integ'])} | "
         f"{'✅' if not r['detect'] else '⚠️ ' + '; '.join(r['detect'])} | {r['summary']} | {r['secs']} |" for r in rows]
    return {"rows": rows, "totals": totals, "n_total": n_total, "n_integ_fail": n_integ_fail,
            "n_detect_miss": n_detect_miss, "report": "\n".join(lines) + "\n"}


def run(here, res, sb):
    """Checks and writes here/REPORT.md -> exit code. If the check itself breaks, the report says so: an old
    report must not stay as the result of this run."""
    target = os.path.join(here, "REPORT.md")
    try:
        r = check(here, res, sb)
    except Exception as exc:  # noqa: BLE001
        with open(target, "w") as f:
            f.write(f"# Integration test report\n\n**CHECKER ERROR: {type(exc).__name__}: {exc}**\n")
        print(f"CHECKER ERROR: {type(exc).__name__}: {exc}")
        return 1
    with open(target, "w") as f:
        f.write(r["report"])
    print(r["totals"])
    return 1 if r["n_integ_fail"] else 0


def main():
    if "--record-inputs" in sys.argv:
        n = record_inputs(HERE, RES, SB)
        print(f"recorded {n} inputs in results/{MANIFEST}")
        return
    sys.exit(run(HERE, RES, SB))


if __name__ == "__main__":
    main()
