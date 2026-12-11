# Tests of `tools/evmlisa` and `tools/evmlisa-conservative`

Focused tests in four areas: the parser, the wrapper scripts, the tools inside SmartBugs, and the
difference between the two tools. They test the tool folders as they are in this checkout; the
scripts, the parser and both `config.yaml` are not changed by this folder.

The files are plain scripts with their own small runner (`PASS`/`FAIL` per test, exit code 1 on a
failure). They are not part of SmartBugs' own test suite (`pytest` collects only the top-level
`tests/`) and need nothing beyond SmartBugs' virtual environment.

## Run

From the SmartBugs root, with the virtual environment set up (`install/setup-venv.sh`). Everything
except the first two commands needs Docker and the image `smartbugs/evmlisa:44ae6dd`
(`docker build --platform linux/amd64 -t smartbugs/evmlisa:44ae6dd tools/evmlisa/docker`).

```bash
export PYTHONPATH="$PWD"; PY=.venv/bin/python; T=tools/evmlisa/tests
$PY $T/parser/test_parser.py          # 31 tests, no Docker, under a second
$PY $T/integration/test_load.py       #  5 tests, no Docker
$PY $T/wrapper/test_wrapper.py        # 31 cases, about 45 seconds
$PY $T/wrapper/test_profiles.py       #  5 tests, two of them run EVMLiSA itself
$T/integration/run_tests.sh           # the suite through ./smartbugs, about 9 minutes
```

`run_tests.sh` runs both tools on the fixtures in `integration/contracts/` and on all SmartBugs
samples, copies the results to `integration/results/`, checks them (`check.py`, writes
`integration/REPORT.md`) and reparses them (`reparse_check.py`). The results folder is ignored by
SmartBugs' `.gitignore`. Its archive `integration/results-raw.tar.xz` is not (since SmartBugs 2.2.0), so
it shows up as an untracked file after a run.

## 1. Parser (`parser/test_parser.py`)

Synthetic logs and tar archives go directly into `parser.parse()`, and the whole result is compared.

- one example of each finding type (reentrancy, definite and possible tx.origin, definite and
  possible randomness dependency), in runtime mode (with `address`) and in Solidity mode (with
  `contract`, without `address`, `line` or `column`)
- several calls leading to one SSTORE become one finding that lists all call pcs; duplicated
  warnings give one finding each
- the parsed counts are compared with the counts in EVMLiSA's JSON report; a mismatch is a fail and
  no finding is dropped
- malformed protocol lines, a missing report, malformed JSON, a missing or corrupt tar archive and a
  container without exit code are fails
- ten warning texts that differ from the known ones by one token (no `(line n)`, another certainty
  level, no full stop, ...) are each an "unknown warning" fail and never a finding, because the
  parser depends on the exact log text of EVMLiSA `44ae6dd`

## 2. Wrapper (`wrapper/`)

`harness.py` starts the scripts of `tools/evmlisa/scripts` inside the image the way SmartBugs does
(`sb/docker.py`): a temporary `/sb` folder with the input and `bin/`, the entrypoint string of the
tool's `config.yaml`, user root, no network. Then it gives the container log, the exit code and the
tar of `/output/` to the real parser. Two programs are replaced, so that every outcome can be
produced on demand and in a second: `stubs/java` (records its arguments and the bytecode it was
given, then plays an EVMLiSA outcome) and `stubs/solc` (writes prepared `.bin-runtime` files).

| Group | Cases in `test_wrapper.py` |
|---|---|
| runtime input accepted | plain hex, `0x` prefix, `0X` and uppercase digits, inner spaces/tabs and CRLF, a second line, a file name with a space |
| runtime input refused | empty (three forms), odd length, not hex, byte-order mark |
| Solidity | several contracts with an interface, only an interface, findings keep their contract, `--main` with a present and a missing contract, unlinked library placeholders (solc 0.4 with a space in the path, solc ≥ 0.5), compilation failure, one invalid contract among valid ones |
| EVMLiSA outcomes | timeout, crash, handled error, unexplained exit code, exit code 127 not mistaken for `--main`, exit code 0 without a report, container stopped by SmartBugs' own timeout |
| deadline | warnings printed before a timeout are kept; the budget of a file is used up before a later contract starts (it is never started, both are reported); first contract finished, second timed out |

Every case ends with `assert_not_clean`: if the execution did not finish for everything it had to
analyse, the result must contain an error or a fail. What had to be analysed is taken from the
inputs of the test, not from what the wrapper announced. So an incomplete execution is never
recorded as a clean result without findings.

## 3. SmartBugs (`integration/`)

`test_load.py` calls SmartBugs' own functions, without Docker: both tools load with a `solidity`
and a `runtime` mode; `bin` and `parser` of `evmlisa-conservative` resolve to the scripts and the
parser of `evmlisa`; the metadata of the five finding names is the same in both `findings.yaml`;
`.sol` and `.rt.hex` files get tasks, a plain `.hex` does not (unless `--runtime`); `--main` with a
file that has no contract of its name.

`run_tests.sh` goes through the `./smartbugs` command line. `expected.json` lists the runs and what
is expected per file; `check.py` compares. A check is one of two kinds:

| Kind | Meaning | A failure is |
|---|---|---|
| integration | one result per input and tool; expected errors, fails, infos and exit codes; and for every result the checks below | a defect of the integration (exit code 1) |
| detection | ground truth of the fixture: bug found, negative not flagged | EVMLiSA's behaviour: listed in the report, not a failure |

Checked for every result, without an entry in `expected.json`:

- **task:** the entrypoint SmartBugs recorded is exactly the tool's script with the file, the
  run's `--timeout` and `--main` and this tool's EVMLiSA options; image; parser path and version;
  a nonzero exit code never comes with a result that has neither errors nor fails
- **metadata:** every SARIF rule carries the classification, severity and short description of
  this tool's `findings.yaml`
- **positions:** a runtime finding has a pc whose opcode is a sink of its checker (SSTORE for
  reentrancy, JUMPI for tx.origin, JUMP/JUMPI/SSTORE/SHA3/RETURN for randomness), and its SARIF
  region is line 1, column 1+2·pc; a Solidity finding has its contract and no address, line,
  column or SARIF region, because EVMLiSA reports program counters, not source lines

| Run | Inputs | What it adds |
|---|---|---|
| `integ-v04`, `integ-v08` | eight contracts each as `.sol` and `.rt.hex` (solc 0.4.26, 0.8.24): positive and negative for each property, a clean one, a file with an interface, a helper and a vulnerable contract | findings attributed to the right contract; which contracts of a file are analysed |
| `integ-edge` | compile error, interface only, empty / non-hex / odd / `0x` / `0X` + uppercase `.rt.hex`, file names with spaces, old pragmas, solc 0.4.0 against 0.4.26, unlinked libraries | errors instead of clean results; exit codes |
| `integ-main` | `--main` with a matching and a non-matching file name | only the main contract is analysed; exit code 127 gives SmartBugs' standard fail |
| `integ-timeout` | a slow contract with `--timeout 60` | the wrapper stops EVMLiSA at 54 s (exit code 124, error) before SmartBugs would kill the container |
| `integ-tasks` | one contract as `.sol`, `.rt.hex` and plain `.hex` | the plain `.hex` gets no task |
| `integ-profiles` | `contracts/profiles/DynJump.rt.hex` | see area 4 |
| `integ-limits` | `contracts/limits/TopSinks.rt.hex` | a known limitation of EVMLiSA (see the README there) |
| `integ-samples` | all SmartBugs samples, tool `evmlisa` | no errors and no fails on any sample |

`reparse_check.py` copies the results, deletes every `result.json` and `result.sarif` in the copy,
runs `python -m sb.reparse --sarif` and compares the rebuilt files with the originals.

## 4. Difference between the two tools

`contracts/profiles/DynJump.rt.hex` is the runtime code of a small contract (1077 bytes, solc
0.8.24) on which EVMLiSA with the options of `evmlisa` cannot resolve two jumps.

| | `evmlisa` | `evmlisa-conservative` |
|---|---|---|
| arguments passed to EVMLiSA | `--stack-size 40 --stack-set-size 10` | `--link-unsound-jumps-to-all-jumpdest` |
| resolved jumps (of 65) | 62 | 65 |
| edges of the control-flow graph | 658 | 821 |
| result | no finding, info "incomplete control-flow graph: 2 unsound ... jumps" | Reentrancy at pc 338 and 537 |

`wrapper/test_profiles.py` asserts the exact argument list per tool (for `.rt.hex` and for every
contract of a `.sol` file), that both use the same image, scripts and parser, and the table above
with the real EVMLiSA. Run `integ-profiles` asserts the same findings through SmartBugs and that
the findings of the two tools differ.

## Result of my run

`integration/REPORT.md` is the report of my run of 20 Nov 2026 in this checkout (commit `e60d5774`
plus this folder; SmartBugs 2.1.6, image `sha256:00e8db38…`, macOS on Apple silicon):

- parser 31/31, load 5/5, wrapper 31/31, profiles 5/5
- suite: 209 results, **0 integration failures**, all 209 results reparse identically
- 7 detection deviations, all EVMLiSA's behaviour:

| Deviation | Tool | Explanation |
|---|---|---|
| `v08/ReentrancyNeg` (`.sol`, `.rt.hex`): 2 × Reentrancy | conservative | over-approximation: linking the unresolved jumps to all jump destinations adds paths that do not exist |
| `edge/Solc040.sol`: reentrancy missed | both | the same source compiled with solc 0.4.26 (`Solc040_0426.sol`) is found by both |
| `edge/Unlinked08.sol`: reentrancy missed | `evmlisa` | incomplete control-flow graph, reported as info; the conservative tool finds it |
| `limits/TopSinks.rt.hex`: 1 of 11 tx.origin sinks missed | `evmlisa` | no info, all jumps counted as resolved |
| `limits/TopSinks.rt.hex`: 3 of 11 missed | conservative | same |

## Things to know

- **The profile fixture guards the configuration, it does not measure detection.** Its source
  contract updates the state before the external call, so the two extra warnings of the
  conservative tool are over-approximation. I could not build a smaller hand-written fixture on
  which the two option sets differ. The exact values come from EVMLiSA itself; they were the same
  in every run I made, but EVMLiSA is not deterministic on every input.
- **SARIF column for files that start with `0x`.** SmartBugs strips the prefix before the analysis
  but computes the column for the original file, so the column is two characters early there. The
  report marks these rows; for files without a prefix the column is the first hex digit of the
  opcode.
- **Order of the SARIF rules.** SmartBugs builds the rule list of `result.sarif` from a Python set,
  so the same findings can give files that differ between two processes. `reparse_check.py`
  therefore compares the rules sorted by id; `result.json` is compared as it is.
- **`reparse` launcher.** The `./reparse` script splits paths that contain spaces; the check calls
  `python -m sb.reparse`.
- The SARIF checks say nothing for results without findings, and "Tx.Origin (possible)" does not
  occur in any result of the suite; its metadata is tested in `test_load.py` and in the parser tests.
- The `.rt.hex` fixtures were compiled with `solc --bin-runtime` in the version named in the
  source (0.4.26 in `v04/`, 0.8.24 in `v08/`); the samples run uses the compilers SmartBugs selects.

## Files

```
README.md                 this file
provenance.sh             records what a suite run used (commit, tool folders, image)
parser/test_parser.py     area 1
wrapper/harness.py        runs one task without SmartBugs
wrapper/stubs/java, solc  stand-ins for the JVM and the compiler
wrapper/test_wrapper.py   area 2
wrapper/test_profiles.py  area 4
integration/test_load.py  area 3, without Docker
integration/run_tests.sh, check.py, expected.json, reparse_check.py   area 3, through ./smartbugs
integration/contracts/    fixtures (READMEs in limits/, profiles/, tasks/, timeout/)
integration/REPORT.md     report of my run
```
