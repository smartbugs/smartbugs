#!/usr/bin/env python3
"""Runs the unchanged wrapper script inside the SolAST image, the way SmartBugs starts it.

One call of run_case() = one SmartBugs task without SmartBugs: a temporary /sb folder with the input file and
bin/ (a copy of the tool's scripts folder), the entrypoint taken from the tool's config.yaml and expanded like
SmartBugs does, the container started through the Docker SDK with the same arguments (root, no network), then the
container log, the exit code and the tar of /output/ handed to the real parser.

One program is replaced, so that every outcome can be produced on demand and in a second: stubs/node, first in
PATH. It passes the import counter on to the image's own node and plays SolAST for the scan call (report, parse
error, caught detector error, crash, exit code, hang; see stubs/node).
With real=True the image's own node runs SolAST itself.
With kill_after=<seconds> the harness also plays SmartBugs' own timeout: it waits that long, then stops the
container and passes exit code None to the parser, as sb/docker.py does.

Run with SmartBugs' Python (Docker SDK, yaml, and the parser imports sb.parse_utils):
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import dataclasses
import importlib.util
import os
import shutil
import string
import tempfile
import time

import docker
import requests
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
# the tool folder: smartbugs-tool/solast-0.2.0 in the integration repository, or tools/solast-0.2.0 itself when
# the tests live inside SmartBugs (tools/solast-0.2.0/tests/wrapper)
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "smartbugs-tool", "solast-0.2.0") if os.path.isdir(os.path.join(ROOT, "smartbugs-tool")) else ROOT
STUBS = os.path.join(HERE, "stubs")

spec = importlib.util.spec_from_file_location("solast_parser", os.path.join(TOOL, "parser.py"))
PARSER = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PARSER)

with open(os.path.join(TOOL, "config.yaml")) as _f:
    CONFIG = yaml.safe_load(_f)
IMAGE = CONFIG["image"]
IMAGE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class ImageMissing(Exception):
    pass


@dataclasses.dataclass
class Case:
    exit_code: object   # exit code of the container; None if the harness had to stop it (kill_after)
    log: list           # container log (stdout and stderr), as SmartBugs passes it to the parser
    protocol: list      # the SOLAST_* lines of the log, in order
    output: bytes       # tar of /output/, as SmartBugs passes it to the parser (None if there is none)
    argv: list          # arguments the stub node received for the scan call ([] if it was never called)
    bin_log: str        # $BIN/log: the command line the wrapper recorded
    entrypoint: str     # the expanded entrypoint
    duration: float
    findings: list
    infos: set
    errors: set
    fails: set


def run_case(source, name="Case.sol", timeout=0, mode="ok", report=None, kill_after=None, real=False):
    """Runs one task on a file with this source.

    mode        what the stub node does for the scan call, see stubs/node (default "ok")
    report      NDJSON lines the stub writes as SolAST's report (default: none, an empty report)
    kill_after  seconds after which the harness stops the container, like SmartBugs at its --timeout
                (then exit_code is None)
    real        run the image's node (SolAST itself) instead of the stub
    """
    client = docker.from_env()
    try:
        client.images.get(IMAGE)
    except docker.errors.ImageNotFound:
        raise ImageMissing(f"Docker image {IMAGE} not found; build it first: "
                           f"docker build --platform linux/amd64 -t {IMAGE} <folder with the tool's Dockerfile>") from None
    entrypoint = string.Template(CONFIG["solidity"]["entrypoint"]).substitute(
        FILENAME=f"/sb/{name}", TIMEOUT=timeout, BIN="/sb/bin", MAIN=0)
    case_dir = tempfile.mkdtemp(prefix="solast-wrapper-")
    sbdir, stub = os.path.join(case_dir, "sb"), os.path.join(case_dir, "stub")
    container = None
    try:
        os.mkdir(sbdir)
        os.mkdir(stub)
        with open(os.path.join(sbdir, name), "w", newline="", encoding="utf-8") as f:
            f.write(source)
        shutil.copytree(os.path.join(TOOL, CONFIG["bin"]), os.path.join(sbdir, "bin"))
        shutil.copytree(STUBS, os.path.join(case_dir, "stubs"))
        os.chmod(os.path.join(case_dir, "stubs", "node"), 0o755)
        with open(os.path.join(stub, "mode"), "w") as f:
            f.write(mode)
        if report is not None:
            with open(os.path.join(stub, "report"), "w", newline="", encoding="utf-8") as f:
                f.write("".join(line + "\n" for line in report))

        start = time.time()
        container = client.containers.run(
            image=IMAGE, entrypoint=entrypoint, command=None, detach=True, user=0, network="none",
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
            chunks, _ = container.get_archive(CONFIG["output"])
            output = b"".join(chunks)
        except docker.errors.NotFound:
            output = None

        def read(path):
            return open(path, encoding="utf-8").read() if os.path.isfile(path) else ""

        findings, infos, errors, fails = PARSER.parse(exit_code, log, output)
        return Case(exit_code, log, [line for line in log if line.startswith("SOLAST_")], output,
                    read(os.path.join(stub, "argv")).splitlines(), read(os.path.join(sbdir, "bin", "log")),
                    entrypoint, duration, findings, set(infos), set(errors), set(fails))
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except docker.errors.APIError:
                pass
        shutil.rmtree(case_dir, ignore_errors=True)


def clean(case):
    """A result that says: analysed, nothing found, nothing wrong."""
    return not case.findings and not case.errors and not case.fails


def never_clean_unless_complete(case, complete):
    """The key assertion of the wrapper tests: an execution that did not finish normally must never be recorded
    as a result without errors and fails. complete is what the test knows from the outcome it asked the stub
    for, not what the wrapper reports about itself."""
    if complete:
        assert not case.errors and not case.fails, f"complete run with errors or fails: {case.errors} {case.fails}"
    else:
        assert case.errors or case.fails, f"incomplete run recorded without error or fail: {case.log}"


def run_tests(tests):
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
    case = run_case("pragma solidity 0.8.24;\ncontract A {}\n")
    assert case.exit_code == 0 and clean(case), (case.exit_code, case.log)
    assert [p.split()[0] for p in case.protocol] == ["SOLAST_IMPORTS", "SOLAST_EXIT", "SOLAST_REPORT"], case.protocol
    print(f"harness ok ({case.duration:.1f} s per container)")


if __name__ == "__main__":
    self_check()
