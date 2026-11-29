#!/usr/bin/env python3
"""SmartBugs-side tests of tools/solast-0.2.0 and its alias tools/solast that need no Docker.

They call SmartBugs' own functions (the ones behind the ./smartbugs command line): tool discovery, the alias,
the parser as SmartBugs loads it, the finding metadata, the entrypoint and the creation of tasks by file
extension.

In the integration repository the tool folders are installed first (smartbugs-tool/install.sh), so the tests see
the committed state; inside SmartBugs (tools/solast-0.2.0/tests) they are already in place. Run with SmartBugs'
Python:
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
import sb.tools

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
ID, ALIAS = "solast-0.2.0", "solast"
IMAGE = "smartbugs/solast:0.2.0"
PARSER_VERSION = "2026/11/13"
RULES, CLASSIFIED = 313, 93
# rule id -> classification, as written in findings.yaml (one rule of each class the suite's fixtures use)
PINNED = {
    "classic-reentrancy": "SWC-107, DASP-1",
    "unsafe-tx-origin": "SWC-115, DASP-2",
    "timestamp-manipulation": "SWC-116, DASP-8",
    "insecure-randomness": "SWC-120, DASP-6",
    "integer-overflow": "SWC-101, DASP-3",
}

TESTS = []


def test(f):
    TESTS.append(f)
    return f


def install():
    script = os.path.join(REPO, "smartbugs-tool", "install.sh")
    if os.path.isfile(script):   # only in the integration repository
        subprocess.run([script, str(sb.cfg.SB_HOME)], check=True, stdout=subprocess.DEVNULL)


def one(tool_id):
    tools = sb.tools.load([tool_id])
    assert len(tools) == 1, [(t.id, t.mode) for t in tools]
    return tools[0]


@test
def tool_loads_with_one_solidity_mode():
    t = one(ID)
    assert (t.id, t.mode, t.image, t.output) == (ID, "solidity", IMAGE, "/output/"), (t.id, t.mode, t.image, t.output)
    # SolAST parses the source itself: no compiler is requested, so a file needs no pragma to get a task
    assert not t.solc, t.solc
    scripts = os.path.realpath(os.path.join(str(sb.cfg.TOOLS_HOME), ID, "scripts"))
    assert os.path.realpath(t.absbin) == scripts, t.absbin
    wrapper = os.path.join(scripts, "do_solidity.sh")
    assert os.path.isfile(wrapper) and os.access(wrapper, os.X_OK), wrapper
    assert os.path.isfile(os.path.join(scripts, "count_imports.js"))


@test
def alias_resolves_to_the_versioned_tool():
    a, t = one(ALIAS), one(ID)
    # the alias is replaced by the tool it names: results are stored under solast-0.2.0
    assert a.id == ID, a.id
    assert a.dict() == t.dict(), (a.dict(), t.dict())


@test
def parser_loads_as_smartbugs_loads_it():
    module = sb.parsing.get_parser(one(ID).dict())   # as SmartBugs loads it for parsing and reparse
    assert os.path.realpath(module.__file__) == os.path.realpath(os.path.join(str(sb.cfg.TOOLS_HOME), ID, "parser.py"))
    assert module.VERSION == PARSER_VERSION, module.VERSION
    assert len(module.FINDINGS) == RULES, len(module.FINDINGS)


@test
def findings_metadata_complete_and_pinned():
    names = sb.parsing.get_parser(one(ID).dict()).FINDINGS
    classified = 0
    for name in sorted(names):
        info = sb.tools.info_finding(ID, name)
        assert info.get("descr_short"), name
        assert info.get("level") in ("error", "warning", "note"), (name, info.get("level"))
        classified += 1 if info.get("classification") else 0
    assert classified == CLASSIFIED, classified
    for name, classification in PINNED.items():
        assert sb.tools.info_finding(ID, name)["classification"] == classification, name
    # every name the parser can produce is described, and nothing else is
    assert set(sb.tools.info_findings[ID]) == set(names), set(sb.tools.info_findings[ID]) ^ set(names)


@test
def entrypoint_is_the_configured_one():
    t = one(ID)
    assert t.dict()["entrypoint"] == "'$BIN/do_solidity.sh' '$FILENAME' '$TIMEOUT' '$BIN'", t.dict()["entrypoint"]
    # the expanded command line, as it is passed to the container: file, timeout and bin, and no main contract
    cmd = t.entrypoint("/sb/X.sol", 60, "/sb/bin", 0)
    assert cmd == "'/sb/bin/do_solidity.sh' '/sb/X.sol' '60' '/sb/bin'", cmd
    assert t.entrypoint("/sb/X.sol", 60, "/sb/bin", 1) == cmd


def tasks_for(folder, **options):
    settings = sb.settings.Settings()
    settings.tools = [ALIAS]
    for k, v in options.items():
        setattr(settings, k, v)
    settings.freeze()
    files = sb.smartbugs.collect_files([(None, os.path.join(folder, "*"))])
    tasks = sb.smartbugs.collect_tasks(files, sb.tools.load([ALIAS]), settings)
    return files, sorted((t.tool.id, t.tool.mode, os.path.basename(t.absfn), t.solc_version) for t in tasks)


@test
def task_creation_by_extension():
    # no Docker: SmartBugs only has to decide which tasks exist
    saved = (sb.docker.is_loaded, sb.logging.quiet)
    sb.docker.is_loaded = lambda image: True
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("X.sol", "pragma solidity 0.8.24;\ncontract X {}\n"),
                               ("NoPragma.sol", "contract NoPragma {}\n"),
                               ("X.hex", "6080604052\n"), ("X.rt.hex", "6080604052\n")):
                with open(os.path.join(tmp, name), "w") as f:
                    f.write(text)
            sol = [(ID, "solidity", "NoPragma.sol", None), (ID, "solidity", "X.sol", None)]
            files, tasks = tasks_for(tmp)
            assert len(files) == 4, files
            # .sol gets a task, with or without pragma and without a compiler; .hex and .rt.hex get none
            assert tasks == sol, tasks
            # --runtime only changes how SmartBugs reads a .hex file; the tool has no runtime mode
            assert tasks_for(tmp, runtime=True)[1] == sol
            # --main: both files contain a contract of their name, nothing changes
            assert tasks_for(tmp, main=True)[1] == sol
            # --main with a file that has no contract of its name: SmartBugs refuses ...
            with open(os.path.join(tmp, "Wrong.sol"), "w") as f:
                f.write("pragma solidity 0.8.24;\ncontract Other {}\n")
            try:
                tasks_for(tmp, main=True)
                raise AssertionError("expected SmartBugsError for Wrong.sol with --main")
            except sb.errors.SmartBugsError as e:
                assert "Contract 'Wrong' not found" in str(e), e
            # ... unless told to continue; the file still gets its task
            sb.logging.quiet = True   # SmartBugs would print the same message as a warning
            _, tasks = tasks_for(tmp, main=True, continue_on_errors=True)
            assert len(tasks) == 3 and (ID, "solidity", "Wrong.sol", None) in tasks, tasks
    finally:
        sb.docker.is_loaded, sb.logging.quiet = saved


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
