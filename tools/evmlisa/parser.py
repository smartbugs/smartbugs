"""SmartBugs parser for EVMLiSA (used by tools/evmlisa and tools/evmlisa-conservative).

Input (see scripts/*.sh):
  log     stdout of the wrapper scripts: EVMLISA_* protocol lines, up to 5 solc error lines,
          the --main "not found" message and, if EVMLiSA crashed, its stderr (stack trace)
  output  tar of /output/: per analysed contract <name>.json (EVMLiSA's JSON report) and
          <name>.log (EVMLiSA's full log), plus solc-output.log in Solidity mode

Protocol lines (one token per name; the wrappers make names safe):
  EVMLISA_MODE solidity            Solidity mode (names are contract names)
  EVMLISA_PLAN <name>              <name> will be analysed
  EVMLISA_NO_CODE <name>           contract without runtime code (interface / abstract)
  EVMLISA_LINKED <name> <n>        n unlinked library placeholders replaced by the zero address
  EVMLISA_CONTRACT <name> exit=<c> EVMLiSA finished for <name> with exit code c
  EVMLISA_WARNING <name> <text>    one checker warning of <name>
  EVMLISA_TIMEOUT <name>           analysis of <name> stopped (or skipped) at the deadline
  EVMLISA_ERROR <name|-> <msg>     error reported by the wrapper or by EVMLiSA ("-" = whole file)
  EVMLISA_SOLC_ERROR               compilation failed

Classification:
  findings  one per checker warning, at the program counter (pc) of the sink. Reentrancy: one per
            SSTORE (several CALLs merged, as EVMLiSA counts them); tx.origin / randomness:
            duplicates removed (EVMLiSA counts distinct warning strings).
            Runtime mode: pc in "address" (SmartBugs' SARIF turns it into "line 1, column 1+2*pc",
            exact for a single-line bare-hex file as SmartBugs uses it). Solidity mode: pc only in
            "message" (SmartBugs would turn "address" into a meaningless column of the .sol file).
  errors    conditions reported by EVMLiSA ("EVMLiSA: ..."), the compiler or the wrapper
            ("EVMLiSA wrapper: ..."): invalid/empty input, compilation error, EVMLiSA error
            message, analysis stopped at the timeout
  infos     contracts without code, replaced library placeholders, incomplete control-flow graphs
  fails     anything that makes the result incomplete or untrustworthy: Java exceptions and
            Docker problems (sb.parse_utils), a planned contract without result, a nonzero
            EVMLiSA exit without explanation, a missing or malformed report, findings that do
            not match EVMLiSA's own counts, protocol violations, a run that neither announced a
            contract nor reported an error. Findings are kept, but a result with fails must not
            be read as "complete".
"""

import io
import json
import re
import tarfile
from typing import Optional

import sb.parse_utils


VERSION = "2026/10/03-2"

FINDINGS = {
    "Reentrancy",
    "Tx.Origin",
    "Tx.Origin (possible)",
    "Randomness Dependency",
    "Randomness Dependency (possible)",
}

SOLIDITY_MODE = "EVMLISA_MODE solidity"
SOLC_ERROR = "EVMLISA_SOLC_ERROR"
PLAN = re.compile(r"^EVMLISA_PLAN (\S+)$")
NO_CODE = re.compile(r"^EVMLISA_NO_CODE (\S+)$")
LINKED = re.compile(r"^EVMLISA_LINKED (\S+) (\d+)$")
CONTRACT = re.compile(r"^EVMLISA_CONTRACT (\S+) exit=(\d+)$")
WARNING = re.compile(r"^EVMLISA_WARNING (\S+) (.*)$")
TIMEOUT = re.compile(r"^EVMLISA_TIMEOUT (\S+)$")
ERROR = re.compile(r"^EVMLISA_ERROR (\S+) (.*)$")
ANY_PROTOCOL = re.compile(r"^EVMLISA_")

# warning texts of the three checkers (EVMLiSA commit 44ae6dd)
REENTRANCY = re.compile(r"^Reentrancy attack at pc (\d+) \(line \d+\) coming from pc (\d+) \(line \d+\)\.$")
TX_ORIGIN = re.compile(r"^\[(DEFINITE|POSSIBLE)\] Tx\.Origin attack at pc (\d+) \(line \d+\)\.$")
RANDOMNESS = re.compile(r"^\[(DEFINITE|POSSIBLE)\] Randomness dependency vulnerability at pc (\d+) \(line \d+\)\.$")

# finding name -> key in EVMLiSA's "vulnerabilities" object (for the cross-check)
JSON_KEY = {
    "Reentrancy": "reentrancy",
    "Tx.Origin": "tx_origin",
    "Tx.Origin (possible)": "tx_origin_possible",
    "Randomness Dependency": "randomness_dependency",
    "Randomness Dependency (possible)": "randomness_dependency_possible",
}


def read_reports(output: Optional[bytes]) -> dict[str, object]:
    """Returns {name: parsed JSON (or None if not parseable)} for all <name>.json in the tar."""
    reports: dict[str, object] = {}
    if not output:
        return reports
    try:
        with io.BytesIO(output) as o, tarfile.open(fileobj=o) as tar:
            for member in tar.getmembers():
                if not member.isfile() or not member.name.endswith(".json"):
                    continue
                name = member.name.split("/")[-1][: -len(".json")]
                f = tar.extractfile(member)
                try:
                    reports[name] = json.loads(f.read()) if f else None
                except ValueError:
                    reports[name] = None  # stack trace or EVMLiSA error message instead of a report
    except tarfile.TarError:
        pass
    return reports


def valid_report(report: object) -> bool:
    """EVMLiSA's JSON report: an object whose "vulnerabilities" object holds integer counts."""
    if not isinstance(report, dict):
        return False
    vulns = report.get("vulnerabilities")
    return isinstance(vulns, dict) and all(isinstance(vulns.get(k), int) for k in JSON_KEY.values())


def parse(
    exit_code: Optional[int], log: list[str], output: Optional[bytes]
) -> tuple[list[dict], set[str], set[str], set[str]]:
    findings: list[dict] = []
    infos: set[str] = set()
    errors, fails = sb.parse_utils.errors_fails(exit_code, log)

    # collect first, judge after the loop: the meaning of a line can depend on later lines
    solidity = SOLIDITY_MODE in log
    planned: list[str] = []
    finished: dict[str, int] = {}  # contract -> EVMLiSA exit code
    timed_out: set[str] = set()
    explained: set[str] = set()  # contracts whose problem is explained by an EVMLISA_* line
    explained_globally = False  # compile error / file-level wrapper error
    reentrancy: dict[tuple[str, int], set[int]] = {}  # (contract, sstore pc) -> call pcs
    taint: dict[tuple[str, str, int], str] = {}  # (name, contract, pc) -> message (deduplicated)
    contract_errors: list[tuple[str, str]] = []  # (contract, message), labelled after the loop

    for line in log:
        if line == SOLIDITY_MODE:
            continue
        if line == SOLC_ERROR:
            errors.add("solc: compilation failed (see solc-output.log)")
            explained_globally = True
        elif m := PLAN.match(line):
            planned.append(m[1])
        elif m := NO_CODE.match(line):
            infos.add(f"contract {m[1]} has no runtime code (interface or abstract)")
        elif m := LINKED.match(line):
            infos.add(f"{m[2]} unlinked library placeholder(s) replaced by the zero address (contract {m[1]})")
        elif m := CONTRACT.match(line):
            # a second CONTRACT line = protocol violation; keep the worse exit code
            if m[1] in finished:
                fails.add(f"parser: duplicate result for contract {m[1]}")
            finished[m[1]] = max(finished.get(m[1], 0), int(m[2]))
        elif m := TIMEOUT.match(line):
            # a timeout is an error (tool did not finish), not a fail (nothing lost); explains exit 124
            timed_out.add(m[1])
            explained.add(m[1])
            errors.add(f"analysis stopped at the timeout (contract {m[1]})")
        elif m := ERROR.match(line):
            if m[1] == "-":
                # "-" = the whole file (before any contract exists)
                explained_globally = True
                errors.add(f"EVMLiSA wrapper: {m[2]}")
            else:
                # per-contract error; the source (EVMLiSA or wrapper) is known only after the loop
                explained.add(m[1])
                contract_errors.append((m[1], m[2]))
        elif m := WARNING.match(line):
            contract, text = m[1], m[2]
            if r := REENTRANCY.match(text):
                # one warning per (SSTORE, CALL) pair, but EVMLiSA counts one per SSTORE: group by SSTORE
                reentrancy.setdefault((contract, int(r[1])), set()).add(int(r[2]))
            elif t := TX_ORIGIN.match(text):
                # POSSIBLE (taint value unknown) gets its own finding name, so it can be filtered later
                name = "Tx.Origin" if t[1] == "DEFINITE" else "Tx.Origin (possible)"
                # keyed by pc: EVMLiSA may log the same warning twice but counts it once
                taint[(name, contract, int(t[2]))] = f"JUMPI at pc {t[2]} depends on tx.origin"
            elif t := RANDOMNESS.match(text):
                name = "Randomness Dependency" if t[1] == "DEFINITE" else "Randomness Dependency (possible)"
                taint[(name, contract, int(t[2]))] = f"sink at pc {t[2]} depends on a block attribute or balance"
            else:
                # unknown warning text = EVMLiSA's output format changed: fail rather than drop findings
                fails.add(f"parser: unknown EVMLiSA warning '{text}' (contract {contract})")
        elif ANY_PROTOCOL.match(line):
            # starts with EVMLISA_ but matched none of the patterns: a wrapper bug or a truncated line
            fails.add(f"parser: malformed protocol line '{line}'")

    # both "contract" and "address" are set; one is removed at the end depending on the mode
    for (name, contract, pc), message in taint.items():
        findings.append({"name": name, "contract": contract, "address": pc, "message": message})
    for (contract, sstore), calls in reentrancy.items():
        pcs = ", ".join(str(c) for c in sorted(calls))
        findings.append({
            "name": "Reentrancy",
            "contract": contract,
            "address": sstore,
            "message": f"SSTORE at pc {sstore} after CALL at pc {pcs}",
        })

    # logs of an older wrapper version have no EVMLISA_PLAN lines: accept them so saved results stay
    # re-parsable, with an info that completeness was not checked
    if not planned and (finished or timed_out):
        planned = sorted(set(finished) | timed_out)
        infos.add("log of an older wrapper version (no EVMLISA_PLAN lines): completeness not checked")

    # completeness of the protocol: every announced contract must have an outcome, and every
    # outcome/warning must belong to an announced contract
    for c in planned:
        if c not in finished and c not in timed_out:
            fails.add(f"no EVMLiSA result for contract {c}")
    for c in set(finished) | timed_out | {f["contract"] for f in findings}:
        if c not in planned:
            fails.add(f"parser: result for contract {c}, which was not announced")

    # errors of a contract that EVMLiSA ran on come from EVMLiSA, the others from the wrapper
    # (input validation before EVMLiSA is started)
    for c, msg in contract_errors:
        source = "EVMLiSA" if c in finished else "EVMLiSA wrapper"
        errors.add(f"{source}: {msg} (contract {c})")

    # per contract: exit code, report schema, counts vs. EVMLiSA's JSON, CFG completeness
    reports = read_reports(output)
    for c, code in finished.items():
        # nonzero exit without a TIMEOUT or ERROR line = EVMLiSA died unreported (e.g. OOM kill): fail
        if code != 0 and c not in explained:
            signal = f", {sb.parse_utils.DOCKER_CODES[code]}" if code in sb.parse_utils.DOCKER_CODES else ""
            fails.add(f"EVMLiSA terminated abnormally (exit {code}{signal}, contract {c})")
        if code != 0:
            continue  # the checks below need a complete report
        # exit 0 promises a report
        if c not in reports:
            fails.add(f"no EVMLiSA report (contract {c})")
            continue
        report = reports[c]
        if not valid_report(report):
            fails.add(f"EVMLiSA report has an unexpected format (contract {c})")
            continue
        # cross-check against EVMLiSA's own counts: a mismatch means a warning line was lost or mis-parsed
        for fname, key in JSON_KEY.items():
            expected = report["vulnerabilities"][key]
            found = sum(1 for f in findings if f["name"] == fname and f["contract"] == c)
            if expected != found:
                fails.add(f"parser: {found} {fname} findings but EVMLiSA counted {expected} (contract {c})")
        # unresolved jumps = parts of the code never analysed: an info, because the tool finished normally
        stats = report.get("statistics")
        stats = stats if isinstance(stats, dict) else {}
        unsound = stats.get("unsound_jumps", 0)
        maybe = stats.get("maybe_unsound_jumps", 0)
        if unsound or maybe:
            infos.add(
                f"incomplete control-flow graph: {unsound} unsound and {maybe} maybe-unsound "
                f"jumps (contract {c}); warnings may be missing"
            )

    # the generic EXIT_CODE_n error adds nothing if every problem is explained by an EVMLISA_* line
    # or reported as a specific fail above
    unexplained = [c for c, code in finished.items() if code != 0 and c not in explained]
    if (explained_globally or explained) and not unexplained:
        errors = {e for e in errors if not e.startswith("EXIT_CODE_")}

    # end state: a run must announce at least one contract or report why not (127 = --main mismatch,
    # None = SmartBugs/Docker timeout: both already reported by sb.parse_utils).
    # (also catches a wrapper that never ran: an empty log would otherwise look like a clean result)
    if exit_code not in (None, 127) and not planned and not explained and not explained_globally:
        fails.add("parser: no contract announced and no error reported (wrapper did not run as expected)")

    # mode-dependent fields, removed last because the checks above needed both
    for f in findings:
        if solidity:
            f.pop("address")  # pc stays in the message, see module docstring
        else:
            f.pop("contract")  # runtime mode: "contract" is just the (sanitized) file name

    return findings, infos, errors, fails
