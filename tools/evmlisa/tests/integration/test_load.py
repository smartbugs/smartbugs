#!/usr/bin/env python3
"""SmartBugs-side tests of tools/evmlisa and tools/evmlisa-conservative that need no Docker.

They call SmartBugs' own functions (the ones behind the ./smartbugs command line): tool
discovery, the shared scripts and parser of evmlisa-conservative, the finding metadata, the
entrypoints and the creation of tasks by file extension.

In the integration repository the tool folders are installed first (smartbugs-tool/install.sh),
so the tests see the committed state; inside SmartBugs (tools/evmlisa/tests) they are already in
place. Run with SmartBugs' Python:
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import os
import subprocess
import sys
import tempfile

import sb.cfg
import sb.docker
import sb.errors
import sb.logging
import sb.parsing
import sb.settings
import sb.smartbugs
import sb.solc
import sb.tools

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
IDS = ["evmlisa", "evmlisa-conservative"]
IMAGE = "smartbugs/evmlisa:44ae6dd"
# the EVMLiSA options of each tool: the only intended difference between the two tool folders
EXPECTED_OPTIONS = {
    "evmlisa": "--stack-size 40 --stack-set-size 10",
    "evmlisa-conservative": "--link-unsound-jumps-to-all-jumpdest",
}
# finding name -> (classification, severity), as written in findings.yaml
METADATA = {
    "Reentrancy": ("SWC-107, DASP-1", "high"),
    "Tx.Origin": ("SWC-115, DASP-2", "medium"),
    "Tx.Origin (possible)": ("SWC-115, DASP-2", "low"),
    "Randomness Dependency": ("SWC-116, SWC-120, DASP-6, DASP-8", "low"),
    "Randomness Dependency (possible)": ("SWC-116, SWC-120, DASP-6, DASP-8", "low"),
}

TESTS = []


def test(f):
    TESTS.append(f)
    return f


def install():
    script = os.path.join(REPO, "smartbugs-tool", "install.sh")
    if os.path.isfile(script):   # only in the integration repository
        subprocess.run([script, str(sb.cfg.SB_HOME)], check=True, stdout=subprocess.DEVNULL)


@test
def test_both_tools_load():
    tools = sb.tools.load(IDS)
    assert sorted((t.id, t.mode) for t in tools) == [
        ("evmlisa", "runtime"), ("evmlisa", "solidity"),
        ("evmlisa-conservative", "runtime"), ("evmlisa-conservative", "solidity")], tools
    # no bytecode mode: plain .hex files must not get a task
    assert all(t.mode != "bytecode" for t in tools)
    assert all(t.solc is True for t in tools if t.mode == "solidity")
    assert all(t.output == "/output/" for t in tools)


@test
def test_conservative_shares_scripts_and_parser():
    home = str(sb.cfg.TOOLS_HOME)
    scripts = os.path.realpath(os.path.join(home, "evmlisa", "scripts"))
    parser = os.path.realpath(os.path.join(home, "evmlisa", "parser.py"))
    for name in ("do_runtime.sh", "do_solidity.sh", "prepare_bytecode.sh", "run_evmlisa.sh"):
        path = os.path.join(scripts, name)
        assert os.path.isfile(path) and os.access(path, os.X_OK), path
    modules = set()
    for t in sb.tools.load(IDS):
        # the relative "bin" and "parser" of evmlisa-conservative must end in tools/evmlisa
        assert os.path.realpath(t.absbin) == scripts, (t.id, t.mode, t.absbin)
        assert os.path.realpath(os.path.join(home, t.id, t.parser)) == parser, (t.id, t.mode, t.parser)
        assert t.image == IMAGE, (t.id, t.mode, t.image)
        module = sb.parsing.get_parser(t.dict())   # as SmartBugs loads it for parsing and reparse
        assert module.VERSION == "2026/10/03-2", module.VERSION
        modules.add(os.path.realpath(module.__file__))
    assert modules == {parser}, modules


@test
def test_findings_metadata_identical_and_pinned():
    for name, (classification, severity) in METADATA.items():
        infos = [sb.tools.info_finding(t, name) for t in IDS]
        assert infos[0] == infos[1], name
        assert infos[0]["classification"] == classification, (name, infos[0]["classification"])
        assert infos[0]["severity"] == severity, (name, infos[0]["severity"])
        assert all(infos[0].get(k) for k in ("method", "descr_short", "descr_long")), name
    # every name the parser can produce has metadata, and nothing else is described
    names = sb.parsing.get_parser(sb.tools.load(["evmlisa"])[0].dict()).FINDINGS
    assert names == set(METADATA), names
    for t in IDS:
        sb.tools.info_finding(t, "Reentrancy")
        assert set(sb.tools.info_findings[t]) == set(METADATA), (t, set(sb.tools.info_findings[t]))


@test
def test_entrypoints_differ_only_in_options():
    entry = {(t.id, t.mode): t.dict()["entrypoint"] for t in sb.tools.load(IDS)}
    for mode in ("solidity", "runtime"):
        e, c = entry[("evmlisa", mode)], entry[("evmlisa-conservative", mode)]
        assert f"'{EXPECTED_OPTIONS['evmlisa']}'" in e and "link-unsound" not in e, e
        assert f"'{EXPECTED_OPTIONS['evmlisa-conservative']}'" in c and "stack-s" not in c, c
        assert (e.replace(EXPECTED_OPTIONS["evmlisa"], "OPTS")
                == c.replace(EXPECTED_OPTIONS["evmlisa-conservative"], "OPTS")), (e, c)
    # the expanded command line, as it is passed to the container
    for t in sb.tools.load(IDS):
        cmd = t.entrypoint("/sb/X.rt.hex", 60, "/sb/bin", 0)
        assert cmd.endswith(f"'{EXPECTED_OPTIONS[t.id]}'"), cmd
        assert cmd.startswith(f"'/sb/bin/do_{t.mode}.sh' '/sb/X.rt.hex' '60' '/sb/bin'"), cmd


def tasks_for(folder, **options):
    settings = sb.settings.Settings()
    settings.tools = IDS
    for k, v in options.items():
        setattr(settings, k, v)
    settings.freeze()
    files = sb.smartbugs.collect_files([(None, os.path.join(folder, "*"))])
    tasks = sb.smartbugs.collect_tasks(files, sb.tools.load(IDS), settings)
    return files, sorted((t.tool.id, t.tool.mode, os.path.basename(t.absfn)) for t in tasks)


@test
def test_task_creation_by_extension():
    # no Docker and no compiler download: SmartBugs only has to decide which tasks exist
    saved = (sb.docker.is_loaded, sb.solc.SERVICE, sb.solc.AVAILABLE, sb.solc.path, sb.logging.quiet)
    sb.docker.is_loaded = lambda image: True
    sb.solc.SERVICE, sb.solc.AVAILABLE, sb.solc.path = True, ["0.4.26"], lambda version: "/x/solc"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "X.sol"), "w") as f:
                f.write("pragma solidity ^0.4.24;\ncontract X {}\n")
            for name in ("X.rt.hex", "X.hex"):
                with open(os.path.join(tmp, name), "w") as f:
                    f.write("6080604052\n")
            files, tasks = tasks_for(tmp)
            assert len(files) == 3, files
            assert tasks == [
                ("evmlisa", "runtime", "X.rt.hex"), ("evmlisa", "solidity", "X.sol"),
                ("evmlisa-conservative", "runtime", "X.rt.hex"), ("evmlisa-conservative", "solidity", "X.sol"),
            ], tasks
            # --runtime declares plain .hex files to be runtime code: then they get tasks, too
            _, tasks = tasks_for(tmp, runtime=True)
            assert len(tasks) == 6 and ("evmlisa", "runtime", "X.hex") in tasks, tasks
            # --main: X.sol contains contract X, so nothing changes
            _, tasks = tasks_for(tmp, main=True)
            assert len(tasks) == 4, tasks
            # --main with a file that does not contain a contract of its name: SmartBugs refuses
            with open(os.path.join(tmp, "Wrong.sol"), "w") as f:
                f.write("pragma solidity ^0.4.24;\ncontract Other {}\n")
            try:
                tasks_for(tmp, main=True)
                raise AssertionError("expected SmartBugsError for Wrong.sol with --main")
            except sb.errors.SmartBugsError as e:
                assert "Contract 'Wrong' not found" in str(e), e
            # ... unless told to continue; the file still gets its tasks (the wrapper then exits 127)
            sb.logging.quiet = True   # SmartBugs would print the same message as a warning
            _, tasks = tasks_for(tmp, main=True, continue_on_errors=True)
            assert len(tasks) == 6 and ("evmlisa", "solidity", "Wrong.sol") in tasks, tasks
    finally:
        sb.docker.is_loaded, sb.solc.SERVICE, sb.solc.AVAILABLE, sb.solc.path, sb.logging.quiet = saved


def main():
    install()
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
