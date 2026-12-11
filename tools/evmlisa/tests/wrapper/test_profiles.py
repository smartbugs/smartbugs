#!/usr/bin/env python3
"""Profile-difference regression: evmlisa and evmlisa-conservative on one fixture.

The two SmartBugs tools share the image, the scripts and the parser and differ only in the
EVMLiSA options of their config.yaml. These tests pin that difference at three levels:
the arguments EVMLiSA receives (stub java), the control-flow graph EVMLiSA builds (its own
statistics) and the findings SmartBugs gets (real EVMLiSA, real parser).

Fixture: ../integration/contracts/profiles/DynJump.rt.hex (see the README next to it). With the
options of evmlisa, two jumps stay unresolved; evmlisa-conservative links them to all jump
destinations, which adds edges to the graph and two reentrancy warnings.

This is a regression test against configuration drift, not a claim that the conservative
profile finds more in general: it is neither a superset of evmlisa nor deterministic.

Needs Docker with the image smartbugs/evmlisa:44ae6dd; about 15 seconds.
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file>
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from harness import TOOLS, assert_not_clean, complete, run_case, run_tests, tool_config  # noqa: E402

FIXTURE = os.path.join(HERE, "..", "integration", "contracts", "profiles", "DynJump.rt.hex")
with open(FIXTURE) as f:
    CODE = f.read()

# what run_evmlisa.sh always passes, and what each profile adds between these two parts
AFTER = ["--output-directory-path", "/tmp/evmlisa-out"]


def before(name):
    return ["-jar", "/app/build/libs/evm-lisa-all.jar", "--bytecode-path", f"/tmp/evmlisa-in/{name}.hex", "--checker-all"]


PROFILE_ARGS = {
    "evmlisa": ["--stack-size", "40", "--stack-set-size", "10"],
    "evmlisa-conservative": ["--link-unsound-jumps-to-all-jumpdest"],
}

TESTS = []
REAL = {}   # tool -> Case of the real EVMLiSA run (each profile is run once)


def test(f):
    TESTS.append(f)
    return f


def real(tool):
    if tool not in REAL:
        REAL[tool] = run_case("runtime", CODE, tool=tool, filename="DynJump.rt.hex", timeout=120, real=True)
    return REAL[tool]


def statistics(case):
    return json.loads(case.output_files["DynJump.json"])["statistics"]


@test
def test_each_profile_passes_only_its_own_options():
    # stub java: the exact argument list EVMLiSA is started with
    for tool, args in PROFILE_ARGS.items():
        case = run_case("runtime", CODE, tool=tool, filename="DynJump.rt.hex")
        assert case.argv == {"DynJump": before("DynJump") + args + AFTER}, (tool, case.argv)
        assert_not_clean(case)


@test
def test_each_profile_passes_only_its_own_options_solidity():
    # the same through do_solidity.sh, for every contract of the file
    for tool, args in PROFILE_ARGS.items():
        case = run_case("solidity", "", tool=tool, solc_out={"A": CODE, "B": CODE, "IFace": ""})
        assert case.argv == {"A": before("A") + args + AFTER, "B": before("B") + args + AFTER}, (tool, case.argv)
        assert complete(case)
        assert_not_clean(case)


@test
def test_profiles_share_image_scripts_and_parser():
    a, c = tool_config("evmlisa"), tool_config("evmlisa-conservative")
    assert a["image"] == c["image"] == "smartbugs/evmlisa:44ae6dd", (a["image"], c["image"])
    resolve = lambda tool, path: os.path.realpath(os.path.join(TOOLS, tool, path))  # noqa: E731
    assert resolve("evmlisa", a["bin"]) == resolve("evmlisa-conservative", c["bin"])
    # no "parser" key = SmartBugs' default parser.py in the tool folder
    assert "parser" not in a and resolve("evmlisa-conservative", c["parser"]) == resolve("evmlisa", "parser.py")
    assert not os.path.exists(resolve("evmlisa-conservative", "parser.py"))
    assert not os.path.exists(resolve("evmlisa-conservative", "scripts"))
    # apart from the texts and the shared paths, the configurations differ only in the option string
    strip = lambda cfg, tool: {m: cfg[m]["entrypoint"].replace(" ".join(PROFILE_ARGS[tool]), "OPTS")  # noqa: E731
                               for m in ("solidity", "runtime")}
    assert strip(a, "evmlisa") == strip(c, "evmlisa-conservative")
    assert set(a) - {"bin"} == set(c) - {"bin", "parser"}, (set(a), set(c))


@test
def test_evmlisa_leaves_the_jumps_unresolved():
    case = real("evmlisa")
    assert case.protocol == ["EVMLISA_PLAN DynJump", "EVMLISA_CONTRACT DynJump exit=0"], case.log
    assert case.exit_code == 0 and complete(case)
    assert case.findings == [], case.findings
    assert case.infos == {"incomplete control-flow graph: 2 unsound and 0 maybe-unsound jumps "
                          "(contract DynJump); warnings may be missing"}, case.infos
    assert case.errors == set() and case.fails == set(), case.parsed
    s = statistics(case)
    assert (s["total_jumps"], s["resolved_jumps"], s["unsound_jumps"]) == (65, 62, 2), s


@test
def test_conservative_links_them_and_reports_more():
    case, base = real("evmlisa-conservative"), real("evmlisa")
    assert case.exit_code == 0 and complete(case)
    assert sorted(case.findings, key=lambda d: d["address"]) == [
        {"name": "Reentrancy", "address": 338, "message": "SSTORE at pc 338 after CALL at pc 388"},
        {"name": "Reentrancy", "address": 537, "message": "SSTORE at pc 537 after CALL at pc 388"}], case.findings
    assert (case.infos, case.errors, case.fails) == (set(), set(), set()), case.parsed
    # the expanded control-flow graph: same code, every jump resolved, more edges
    s, b = statistics(case), statistics(base)
    assert (s["total_jumps"], s["resolved_jumps"], s["unsound_jumps"]) == (65, 65, 0), s
    assert s["total_opcodes"] == b["total_opcodes"] and s["total_edges"] > b["total_edges"], (s, b)


if __name__ == "__main__":
    run_tests(TESTS)
