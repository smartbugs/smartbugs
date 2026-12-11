# TopSinks.rt.hex — a known EVMLiSA limitation

Hand-built 249-byte runtime bytecode.

- The calldata length (0–10) selects one of eleven branches; each pushes a different valid
  jump destination and joins at pc 167, where `DUP1; JUMP` (pc 168/169) jumps to it.
- Every destination has its own `ORIGIN`-dependent `JUMPI`. Concrete execution with calldata
  length 0..10 (nonzero tx.origin) reaches all eleven, so EVMLiSA should warn at pcs
  **175, 182, 189, 196, 203, 210, 217, 224, 231, 238, 245**.
- `TopSinks.layout.json`: pc of every branch, sink and warning. `TopSinks.concrete-paths.json`:
  the concrete pc traces for calldata length 0..10.

These are eleven reachable checker sinks in a toy program, not eleven exploitable contracts.

## Observed result (pinned image, evaluation of 2026-10-03)
| Configuration | Tx.Origin findings | Missing pcs | infos / errors / fails | jump statistics |
|---|---:|---|---|---|
| `evmlisa` (`--stack-size 40 --stack-set-size 10`) | 10 | 238 | empty | 33 / 33 resolved, 0 unsound, 0 maybe-unsound |
| `evmlisa-conservative` (`--link-unsound-jumps-to-all-jumpdest`, default 32/8) | 8 | 231, 238, 245 | empty | same |
| control: `--stack-size 40 --stack-set-size 20` | 11 | – | empty | same |

The CFG misses concretely reachable edges while every jump counts as "resolved", so the parser
has no signal for the info "warnings may be missing". The stack-set limit of 20 is only a control
for this fixture, not a fix. Consequence: **neither configuration is sound in general**, and an
empty `infos` list does not mean the analysis was complete. The cause is in the engine
(abstract stack set going to TOP), not in the wrapper or parser.

In the integration suite this case is a **detection deviation** (EVMLiSA behaviour), not an
integration failure. If an engine patch or a new EVMLiSA version is adopted, this case must find
all eleven pcs or report the analysis as incomplete.
