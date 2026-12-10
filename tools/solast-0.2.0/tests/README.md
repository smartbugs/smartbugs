# Tests of `tools/solast-0.2.0` and its alias `tools/solast`

Focused tests in three areas: the parser, the wrapper script, and the tool inside SmartBugs. They test the tool
folder as it is in this checkout; the script, the parser, `findings.yaml` and `config.yaml` are not changed by this
folder.

The files are plain scripts with their own small runner (`PASS`/`FAIL` per test, exit code 1 on a failure). They
are not part of SmartBugs' own test suite (`pytest` collects only the top-level `tests/`) and need nothing beyond
SmartBugs' virtual environment.

## Run

From the SmartBugs root, with the virtual environment set up (`install/setup-venv.sh`). Everything except the first
four commands needs Docker and the image `smartbugs/solast:0.2.0`
(`docker build --platform linux/amd64 -t smartbugs/solast:0.2.0 tools/solast-0.2.0/docker`).

```bash
export PYTHONPATH="$PWD"; PY=.venv/bin/python; T=tools/solast-0.2.0/tests
$PY $T/parser/test_parser.py                 # 44 tests, no Docker, under a second
$PY $T/integration/test_load.py              #  6 tests, no Docker
$PY $T/integration/test_check.py             # 27 tests of the suite's checker, no Docker
$PY $T/integration/test_reparse_check.py     # 10 tests of the reparse comparison, no Docker
$PY $T/wrapper/test_wrapper.py               # 15 tests, SolAST itself in the image, about half a minute
$PY $T/wrapper/test_outcomes.py              # 21 cases with a stub in place of SolAST, about half a minute
$T/integration/run_tests.sh                  # the suite through ./smartbugs, 1 to 2 minutes
```

`run_tests.sh` runs the tool on the fixtures in `integration/contracts/` and on all SmartBugs samples, copies the
results to `integration/results/`, reparses a copy of them and compares (`reparse_check.py`), then checks them
(`check.py`, writes `integration/REPORT.md`). The results folder is ignored by SmartBugs' `.gitignore`. Its
archive `integration/results-raw.tar.xz` is not (since SmartBugs 2.2.0), so it shows up as an untracked file
after a run.

## 1. Parser (`parser/test_parser.py`)

Synthetic logs and tar archives go directly into `parser.parse()`.

- every one of the 313 rule ids goes through `parse()` as its own finding; the set of ids, the rule levels and the
  classes are the ones of `findings.yaml`
- severity and SARIF level are computed as SolAST computes them, including its false-positive downgrade, on both
  thresholds; columns are one-based (SolAST's are zero-based); contract, function, line and column are kept, a
  missing column is omitted and never invented
- the number of findings is checked against the wrapper's witness of the report (line count and SHA-256) and
  against the exit code; a mismatch is a fail and no finding is dropped
- an unknown rule id, a malformed or non-UTF-8 record, a record of the wrong shape, malformed or duplicated
  protocol lines, a report without witness, a missing report and a missing archive are fails; the valid records of
  the same report survive
- a parse error is an error (the input is at fault), an internal error, a caught detector exception and a Node
  stack trace are fails, the deadline is the error "stopped at the timeout", a container stopped by SmartBugs is
  the fail `DOCKER_TIMEOUT`
- duplicates stay: SolAST can report the same rule twice at the same position, and two identical records give two
  findings (see "What does not apply")

## 2. Wrapper (`wrapper/`)

`test_wrapper.py` runs `scripts/do_solidity.sh` in the image with SolAST itself: the count of import directives
(inline, quoted, commented out, inside a string, before a parse error), the witness line for a report with
findings, for a clean file and for a parse error, the deadline (timeout 1 → 1, 5 → 4, 11 → 10, 600 → 540 seconds)
and that the import counter does not use up the deadline.

`harness.py` starts the same script the way SmartBugs does (`sb/docker.py`): a temporary `/sb` folder with the
input and `bin/`, the entrypoint string of the tool's `config.yaml`, user root, no network. Then it gives the
container log, the exit code and the tar of `/output/` to the real parser. One program is replaced, so that every
outcome can be produced on demand and in a second: `stubs/node` passes the import counter on to the image's own
`node` and plays SolAST for the scan call.

| Group | Cases in `test_outcomes.py` |
|---|---|
| complete runs | no findings; findings (count, line, one-based column); a file name with a space; a slow scan that ends before the deadline; the stub and SolAST itself give the same protocol on a clean file |
| what the wrapper passes on | the scan call gets exactly `scan --json --output /output/findings.ndjson <file>`; no deadline without `--timeout`, `timeout 540` for 600; the import count comes from the real `node` |
| input at fault | a parse error is an error, not a fail, and gives no finding |
| SolAST at fault | a caught detector exception (exit 3), a crash with a stack trace, a crash after the report was written, findings with exit code 0, exit code 1 without a report, exit code 0 without a report, an unexplained exit code (4, 137), `node` not found (127, reported in the log, container exit 3) |
| time | a hang ends at the wrapper's deadline as the error "stopped at the timeout"; a scan that ignores the deadline is stopped from outside and is the fail `DOCKER_TIMEOUT` |
| environment | a missing image is one message that names the image and the build command |

Every case ends with the same assertion: an execution that did not finish normally is never recorded as a result
without errors and fails.

## 3. SmartBugs (`integration/`)

`test_load.py` calls SmartBugs' own functions, without Docker: the tool loads with one mode (`solidity`), without a
compiler, with the image and the output folder of `config.yaml`; the alias `solast` gives the same tool and the id
`solast-0.2.0`; the parser loads as SmartBugs loads it; all 313 rules have their metadata and 93 of them a class;
the entrypoint is file, timeout and bin, and no main contract; `.sol` files get a task with or without a pragma,
`.hex` and `.rt.hex` files get none, also with `--runtime`; `--main` with a contract of another name is refused by
SmartBugs unless it is told to continue.

`run_tests.sh` runs the commands listed in `expected.json` through `./smartbugs`:

| Run | Inputs | What it checks |
|---|---|---|
| integ-v04, integ-v08 | 8 contracts each, in 0.4.26 and in 0.8.24 syntax | positive/negative pairs for reentrancy, tx.origin, timestamp randomness; a clean file; two contracts in one file; one-based columns in `result.json` and SARIF |
| integ-edge | parse error, empty file, no pragma, open pragma `^0.4.2`, unresolved import, a file name with a space, only an interface, only an abstract contract | error against clean result, tasks without pragma, the import info |
| integ-timeout | generated `Slow.sol` with `--timeout 30` | the deadline ends as an error, not as "no findings" |
| integ-samples | the 50 SmartBugs samples | no errors, no fails |
| integ-modern | 13 contracts, one post-0.8.0 syntax feature each (0.8.0–0.8.31) | the parser accepts the syntax; one reentrancy positive with line and column |
| integ-tasks | one `.sol`, one `.hex`, one `.rt.hex` | three files collected, one task |
| integ-main | `Bank.sol` with `--main` | the same result as without `--main` |
| integ-main-missing | `Missing.sol` with `--main --continue-on-errors` | SmartBugs reports the missing contract, the task still runs and its result is complete |
| integ-alias | one fixture with `-t solast` | the result is stored and labelled as `solast-0.2.0` |

For every result `check.py` compares: the expected errors, fails and infos; that `result.json` and `result.sarif`
exist and are well-formed; that the SARIF results are the findings (rule, line and level); the exit code (0 without
findings, 1 with findings, another code only where `expected.json` names it); the tool id in `smartbugs.json`; the
class of every SARIF rule against `findings.yaml`; and that every input is the file that was run (SHA-256 recorded
at run time). `check.py` and `reparse_check.py` have their own tests.

After the runs every result is parsed again with SmartBugs' `./reparse --sarif` on a copy: `result.json` must be
byte-identical, `result.sarif` equal as JSON once the rule list is sorted by id.

## Result of my run

From this folder inside a SmartBugs checkout at `4dd95167` with the tool added, image `smartbugs/solast:0.2.0`
built from `tools/solast-0.2.0/docker`:

| Script | Result |
|---|---|
| `parser/test_parser.py` | 44 / 44 |
| `integration/test_load.py` | 6 / 6 |
| `integration/test_check.py` | 27 / 27 |
| `integration/test_reparse_check.py` | 10 / 10 |
| `wrapper/test_wrapper.py` | 15 / 15 |
| `wrapper/test_outcomes.py` | 21 / 21 |
| `integration/run_tests.sh` | 92 results, 0 integration failures, 0 detection deviations; reparse: 92 task folders, 0 differ (`integration/REPORT.md`) |

The tests found no defect in the wrapper or the parser.

## What of the usual checks does not apply to this tool

SolAST reads Solidity source only and the tool has one configuration. There is therefore nothing to test for
runtime-bytecode inputs (prefix, case, empty, odd length, not hex), unlinked library placeholders, runtime
addresses in findings, several calls merged into one finding, a deadline that runs out before a later contract
starts (the file is scanned in one run), and a difference between profiles. A compilation failure has its
counterpart in the parse error.

One point is deliberately different: duplicates are not removed. SolAST is run without `--dedup`, so the result
holds exactly what SolAST reports; a test pins that two identical records stay two findings.

## Things to know

- The detection checks of the suite are a narrow ground truth (four rule ids on 26 of the 41 fixtures); the
  samples run has none. "0 detection deviations" means SolAST behaved as recorded, not that it is accurate.
- A crash, a caught detector exception and an unexplained exit code are produced with the stub; no input is known
  that makes SolAST 0.2.0 fail in these ways.
- SmartBugs builds the SARIF rule list from a set, so two parses of the same task give the rules in another order;
  the rules and the results are the same.
- `./reparse` passes its arguments unquoted: a results path with a space breaks it, so the suite reparses a copy
  in the system's temp folder.
- `--main` only makes SmartBugs check that a contract is named like the file; the wrapper does not receive the
  main contract and SolAST reads the whole file.

## Files

```
README.md               this file
provenance.sh           which code produced a suite run (commit, checksum of the tool folders, image, SmartBugs)
parser/test_parser.py   golden tests of parser.parse()
wrapper/test_wrapper.py   the wrapper with SolAST itself
wrapper/harness.py        one SmartBugs task without SmartBugs
wrapper/stubs/node        stand-in for Node: plays SolAST for the scan call
wrapper/test_outcomes.py  the wrapper's outcomes, produced with the stub
integration/test_load.py           tool loading and task creation, without Docker
integration/run_tests.sh           the suite through ./smartbugs
integration/expected.json          the runs and the expected outcome of every fixture
integration/check.py               compares the results with expected.json, writes REPORT.md
integration/test_check.py          tests of check.py
integration/reparse_check.py       compares the results with a reparsed copy
integration/test_reparse_check.py  tests of reparse_check.py
integration/contracts/             the fixtures (timeout/ and modern/ carry the scripts that made or checked them)
integration/REPORT.md              the report of my run
```
