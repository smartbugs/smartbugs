#!/usr/bin/env python3
"""Runs the unchanged wrapper scripts inside the EVMLiSA image, the way SmartBugs starts them.

One call of run_case() = one SmartBugs task without SmartBugs: a temporary /sb folder with the
input file and bin/ (a copy of the tool's scripts folder, plus solc in Solidity mode), the
entrypoint taken from the tool's config.yaml and expanded like SmartBugs does, the container
started through the Docker SDK with the same arguments (root, no network), then the container
log and the tar of /output/ handed to the real parser.

Two things are replaced, so that every outcome can be produced on demand and in seconds:
  java   stubs/java, first in PATH: records its arguments and the bytecode it was given, then
         plays an EVMLiSA outcome (report, warnings, crash, handled error, exit code, hang)
  solc   stubs/solc, copied to /sb/bin/solc: writes prepared <Contract>.bin-runtime files
With real=True the image's own java runs (used by the profile tests).
With kill_after=<seconds> the harness also plays SmartBugs' own timeout: it waits that long,
then stops the container and passes exit code None to the parser, as sb/docker.py does.

Unlike SmartBugs, the input file is passed as it is (SmartBugs keeps the first line of a .hex
file and strips a lowercase "0x" before the wrapper sees it), so the wrapper's own input checks
are tested with everything a file can contain.

Run with SmartBugs' Python (Docker SDK, yaml, and the parser imports sb.parse_utils):
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import dataclasses
import importlib.util
import io
import json
import os
import re
import shutil
import string
import tarfile
import tempfile
import time

import docker
import requests
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
# the folder with the two tool folders: smartbugs-tool/ in the integration repository, or
# SmartBugs' tools/ when the tests live inside SmartBugs (tools/evmlisa/tests/wrapper)
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOLS = os.path.join(ROOT, "smartbugs-tool") if os.path.isdir(os.path.join(ROOT, "smartbugs-tool")) else os.path.dirname(ROOT)
STUBS = os.path.join(HERE, "stubs")

spec = importlib.util.spec_from_file_location("evmlisa_parser", os.path.join(TOOLS, "evmlisa", "parser.py"))
PARSER = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PARSER)

IMAGE_PATH = "/opt/java/openjdk/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ZERO = {"reentrancy": 0, "tx_origin": 0, "tx_origin_possible": 0,
        "randomness_dependency": 0, "randomness_dependency_possible": 0}
CHECKER = {"Reentrancy": "ReentrancyChecker", "Tx.Origin": "TxOriginChecker",
           "Randomness": "RandomnessDependencyChecker"}
PLAN = re.compile(r"^EVMLISA_PLAN (\S+)$")
DONE = re.compile(r"^EVMLISA_CONTRACT (\S+) exit=0$")


@dataclasses.dataclass
class Case:
    exit_code: object         # exit code of the container; None if the harness had to stop it (kill_after)
    log: list                 # container log (stdout and stderr), as SmartBugs passes it to the parser
    protocol: list            # the EVMLISA_* lines of the log, in order
    output: bytes             # tar of /output/, as SmartBugs passes it to the parser
    output_files: dict        # {file name: content} of that tar
    argv: dict                # {name: arguments the stub java received}
    hex_seen: dict            # {name: bytecode file content the stub java received}
    solc_argv: list           # arguments the stub solc received (Solidity mode)
    entrypoint: str           # the expanded entrypoint
    expected: object          # Solidity mode: contracts the wrapper has to analyse, from the test's inputs
    real: bool                # the image's own java ran, so there is no argv / hex_seen
    duration: float
    findings: list
    infos: set
    errors: set
    fails: set

    @property
    def parsed(self):
        return self.findings, self.infos, self.errors, self.fails


def tool_config(tool):
    with open(os.path.join(TOOLS, tool, "config.yaml")) as f:
        return yaml.safe_load(f)


def report(**counts):
    """EVMLiSA's JSON report with the given vulnerability counts."""
    return {"vulnerabilities": dict(ZERO, **counts), "statistics": {"unsound_jumps": 0, "maybe_unsound_jumps": 0}}


def log_line(warning):
    """A checker warning as EVMLiSA logs it: timestamp, coloured level, checker name, trailing space."""
    checker = next(c for key, c in CHECKER.items() if key in warning)
    return f"2026-10-15 14:18:09,577 [\033[31mWARN\033[m] [{checker}] {warning} \n"


def run_case(mode, input_text, *, tool="evmlisa", filename=None, timeout=0, main=0, java=None,
             warnings=None, counts=None, solc_out=None, solc_fail=False, real=False, kill_after=None):
    """Runs one task. mode: "runtime" or "solidity"; input_text: content of the input file.

    java      {name: stub mode}, see stubs/java (default "ok")
    warnings  {name: [warning text]}, printed by the stub java as EVMLiSA log lines
    counts    {name: {json key: n}}, the vulnerability counts of the stub's JSON report
    solc_out  {contract: text of <contract>.bin-runtime}, written by the stub solc
    solc_fail the stub solc reports a compiler error
    real      run the image's java (EVMLiSA itself) instead of the stub
    kill_after  seconds after which the harness stops the container, like SmartBugs at its
              --timeout (then exit_code is None)
    """
    filename = filename or ("X.rt.hex" if mode == "runtime" else "X.sol")
    cfg = tool_config(tool)
    entrypoint = string.Template(cfg[mode]["entrypoint"]).substitute(
        FILENAME=f"/sb/{filename}", TIMEOUT=timeout, BIN="/sb/bin", MAIN=main)
    # what the wrapper has to analyse, known from the inputs of the test alone (for complete()):
    # in Solidity mode the contracts whose compiled code is not empty, or only the one named like
    # the file with --main; nothing if the compiler fails
    expected = None
    if mode == "solidity":
        with_code = [n for n, text in (solc_out or {}).items() if text.split("\n", 1)[0].strip()]
        expected = [] if solc_fail else [n for n in with_code if not main or n == filename[:-len(".sol")]]
    case_dir = tempfile.mkdtemp(prefix="evmlisa-wrapper-")
    sbdir, stub = os.path.join(case_dir, "sb"), os.path.join(case_dir, "stub")
    container = None
    try:
        os.makedirs(os.path.join(stub, "solc-out"))
        os.mkdir(sbdir)
        with open(os.path.join(sbdir, filename), "w", newline="", encoding="utf-8") as f:
            f.write(input_text)
        # the tool's "bin" folder, resolved as SmartBugs does (evmlisa-conservative: ../evmlisa/scripts)
        shutil.copytree(os.path.join(TOOLS, tool, cfg["bin"]), os.path.join(sbdir, "bin"))
        shutil.copytree(STUBS, os.path.join(case_dir, "stubs"))
        if mode == "solidity":
            # copyfile like SmartBugs: without the executable bit, the wrapper has to set it
            shutil.copyfile(os.path.join(STUBS, "solc"), os.path.join(sbdir, "bin", "solc"))
            for name, text in (solc_out or {}).items():
                with open(os.path.join(stub, "solc-out", f"{name}.bin-runtime"), "w") as f:
                    f.write(text)
            if solc_fail:
                with open(os.path.join(stub, "solc.mode"), "w") as f:
                    f.write("fail")
        # what the stub java does per contract; without these files it prints a report without findings
        for name, stub_mode in (java or {}).items():
            with open(os.path.join(stub, f"{name}.mode"), "w") as f:
                f.write(stub_mode)
        for name, texts in (warnings or {}).items():
            with open(os.path.join(stub, f"{name}.stdout"), "w") as f:
                f.write("".join(log_line(w) for w in texts))
        for name, n in (counts or {}).items():
            with open(os.path.join(stub, f"{name}.stderr"), "w") as f:
                f.write(json.dumps(report(**n), indent=4) + "\n")

        client = docker.from_env()
        start = time.time()
        container = client.containers.run(
            image=cfg["image"], entrypoint=entrypoint, command=None, detach=True, user=0, network="none",
            volumes={sbdir: {"bind": "/sb", "mode": "rw"}, stub: {"bind": "/stub", "mode": "rw"},
                     os.path.join(case_dir, "stubs"): {"bind": "/stubs", "mode": "ro"}},
            # SmartBugs sets no environment; only the stub needs to come first in PATH
            environment=None if real else {"PATH": "/stubs:" + IMAGE_PATH})
        try:
            exit_code = container.wait(timeout=kill_after or 600)["StatusCode"]
        except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError):
            # SmartBugs' timeout (sb/docker.py): stop the container, there is no exit code
            exit_code = None
            container.stop(timeout=1)
        duration = time.time() - start
        log = container.logs().decode("utf8").splitlines()
        try:
            chunks, _ = container.get_archive(cfg["output"])
            output = b"".join(chunks)
        except docker.errors.NotFound:
            output = None

        output_files = {}
        if output:
            with tarfile.open(fileobj=io.BytesIO(output)) as tar:
                for m in tar.getmembers():
                    if m.isfile():
                        output_files[m.name.split("/", 1)[1]] = tar.extractfile(m).read().decode("utf8", "replace")
        argv, hex_seen, solc_argv = {}, {}, []
        for fn in os.listdir(stub):
            path = os.path.join(stub, fn)
            if fn == "solc.argv":
                solc_argv = open(path).read().splitlines()
            elif fn.endswith(".argv"):
                argv[fn[:-5]] = open(path).read().splitlines()
            elif fn.endswith(".hex"):
                hex_seen[fn[:-4]] = open(path).read()
        findings, infos, errors, fails = PARSER.parse(exit_code, log, output)
        return Case(exit_code, log, [line for line in log if line.startswith("EVMLISA_")], output, output_files,
                    argv, hex_seen, solc_argv, entrypoint, expected, real, duration, findings, infos, errors, fails)
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except docker.errors.APIError:
                pass
        shutil.rmtree(case_dir, ignore_errors=True)


def complete(case):
    """True if the run finished normally for everything it had to analyse: exit code 0, and for
    every contract EVMLiSA was started (the stub recorded its arguments), an "exit=0" line was
    printed and /output/ holds a valid JSON report.

    What had to be analysed does not come from the wrapper's own EVMLISA_PLAN lines but from the
    inputs of the test: in Solidity mode the contracts the stub solc produced code for
    (case.expected), in runtime mode the one input file. A wrapper that drops a contract without
    a word is therefore not "complete"."""
    done = {m[1] for line in case.log if (m := DONE.match(line))}
    reports = PARSER.read_reports(case.output)
    started = done if case.real else set(case.argv)
    if case.expected is None:
        names = sorted(started)
        if len(names) != 1:
            return False
    else:
        names = case.expected
    return (case.exit_code == 0 and bool(names)
            and all(n in started and n in done and PARSER.valid_report(reports.get(n)) for n in names))


def assert_not_clean(case):
    """The key assertion of the wrapper tests: an incomplete execution must never be recorded as
    a clean zero-finding result, i.e. SmartBugs must get at least one error or fail."""
    if not complete(case):
        assert case.errors or case.fails, f"incomplete run recorded as clean: {case.log}"


def run_tests(tests):
    """Plain runner (the tests also work with pytest)."""
    import sys
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {t.__name__}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)


def self_check():
    case = run_case("runtime", "6080604052\n", filename="Smoke.rt.hex")
    assert case.protocol == ["EVMLISA_PLAN Smoke", "EVMLISA_CONTRACT Smoke exit=0"], case.log
    assert case.exit_code == 0 and case.hex_seen == {"Smoke": "0x6080604052"}, (case.exit_code, case.hex_seen)
    assert case.argv["Smoke"][-6:-2] == ["--stack-size", "40", "--stack-set-size", "10"], case.argv
    assert sorted(case.output_files) == ["Smoke.json", "Smoke.log"], case.output_files
    assert case.parsed == ([], set(), set(), set()), case.parsed
    assert complete(case)
    print(f"harness ok ({case.duration:.1f} s per container)")


if __name__ == "__main__":
    self_check()
