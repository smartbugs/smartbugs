# Kinds.* — which files get a task

SmartBugs decides by the file extension which mode of a tool applies: `.sol` is Solidity source,
`.rt.hex` runtime code, any other `.hex` deployment code. The two EVMLiSA tools have a `solidity`
and a `runtime` mode and no `bytecode` mode, because EVMLiSA analyses runtime code only.

| File | Content | Expected in run `integ-tasks` |
|---|---|---|
| `Kinds.sol` | the source of `../v04/Clean.sol`, contract renamed | one task per tool, no findings |
| `Kinds.rt.hex` | copy of `../v04/Clean.rt.hex` | one task per tool, no findings |
| `Kinds.hex` | the same bytes under a plain `.hex` name | **no task** for either tool (`"no_task": true` in `expected.json`) |

`Kinds.hex` holds runtime code only so that the three files are the same contract; SmartBugs
never opens it for these tools. With `--runtime` SmartBugs treats plain `.hex` files as runtime
code and they do get tasks; `test_load.py` checks that without Docker.
