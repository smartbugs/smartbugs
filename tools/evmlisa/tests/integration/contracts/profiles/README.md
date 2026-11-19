# DynJump.rt.hex — fixture for the difference between the two tools

`evmlisa` and `evmlisa-conservative` share the image, the scripts and the parser; only the
EVMLiSA options in their `config.yaml` differ. This fixture is a contract on which that
difference is visible, so a test notices when the two configurations drift (same options in
both, or an option lost).

**Source:** a copy of `../v08/ReentrancyNeg.rt.hex`, the runtime code of
`../v08/ReentrancyNeg.sol` compiled with solc 0.8.24.
1077 bytes, 660 opcodes, 65 jumps. With the options of `evmlisa`, EVMLiSA cannot resolve the
target of two of these jumps.

## Observed result (image `smartbugs/evmlisa:44ae6dd`, 19 Nov 2026, four runs each, identical)

| | `evmlisa` | `evmlisa-conservative` |
|---|---|---|
| EVMLiSA options | `--stack-size 40 --stack-set-size 10` | `--link-unsound-jumps-to-all-jumpdest` |
| resolved jumps (of 65) | 62 | 65 |
| unsound jumps | 2 | 0 |
| edges of the control-flow graph | 658 | 821 |
| findings | none | Reentrancy at pc 338 and pc 537 (CALL at pc 388) |
| info | `incomplete control-flow graph: 2 unsound and 0 maybe-unsound jumps` | none |

The same values are in the results of 15 Oct 2026 for `v08/ReentrancyNeg.rt.hex`.

## What the tests assert

- `wrapper/test_profiles.py`: the argument list EVMLiSA is started with per tool, for
  `.rt.hex` and for every contract of a `.sol` file, the shared image, scripts and parser, and the table above (EVMLiSA's statistics and the parser's
  result), with the real EVMLiSA.
- the integration suite (run `integ-profiles` in `expected.json`), through the SmartBugs command
  line, all as integration checks: the entrypoint recorded in `smartbugs.json` carries each
  tool's options, the findings are exactly those of the table (`findings_exactly`), the info
  about unresolved jumps appears for `evmlisa` only, and the findings of the two tools differ.
  EVMLiSA's statistics (resolved jumps, edges) are checked in `test_profiles.py` only.

## What this fixture does not show

It is a regression test for the configuration, not a statement about detection quality. The
source contract updates its state before the external call (checks-effects-interactions), so
the two reentrancy warnings of the conservative profile are over-approximation: linking the
unresolved jumps to all jump destinations adds paths that do not exist in the contract. In run
`integ-v08` the same result is therefore listed as a detection deviation. In general the
conservative profile is neither a superset of `evmlisa` nor deterministic.
