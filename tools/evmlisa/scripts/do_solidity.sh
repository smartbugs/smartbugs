#!/bin/sh
# SmartBugs entrypoint for Solidity source (*.sol).
# Usage: do_solidity.sh <file> <timeout> <bin> <main> <evmlisa options>
#
# EVMLiSA only analyses runtime bytecode, so we compile first. The compiler is the one
# SmartBugs selected from the pragma and copied to $BIN/solc ("solc: yes" in config.yaml);
# nothing is downloaded inside the container.

FILENAME="$1"
TIMEOUT="$2"
BIN="$3"
MAIN="$4"
OPTS="$5"

mkdir -p /output /tmp/evmlisa-in /tmp/evmlisa-solc || { echo "EVMLISA_ERROR - cannot create work directories"; exit 1; }
# SmartBugs copies solc without the executable bit (same chmod as Mythril's do_solidity.sh)
chmod +x "$BIN/solc" || { echo "EVMLISA_ERROR - injected solc is not available"; exit 1; }

# one absolute deadline for compilation and all contracts of the file (0 = no --timeout given)
DEADLINE=0
if [ "$TIMEOUT" -gt 0 ]; then
    DEADLINE=$(( $(date +%s) + (TIMEOUT * 9 + 9) / 10 ))
fi

# writes one <Contract>.bin-runtime per contract (empty for interfaces/abstract contracts);
# the compiler log is "solc-output.log" (a hyphen cannot occur in a contract name, so it never
# collides with the per-contract /output/<Contract>.log files);
# --bin-runtime: one plain file per contract; the image has no Python/jq for --combined-json
if ! "$BIN/solc" --bin-runtime -o /tmp/evmlisa-solc "$FILENAME" > /output/solc-output.log 2>&1; then
    # marker + first error lines for SmartBugs' log; the full compiler output stays in /output/solc-output.log
    echo "EVMLISA_SOLC_ERROR"
    grep -i "error" /output/solc-output.log | head -n 5
    exit 1
fi

# tells the parser that the names below are contract names (pc goes into the message, not "address")
echo "EVMLISA_MODE solidity"

# option --main: analyse only the contract named like the file
CONTRACT=$(basename "$FILENAME" .sol)
if [ "$MAIN" -eq 1 ]; then
    if [ ! -f "/tmp/evmlisa-solc/$CONTRACT.bin-runtime" ]; then
        # 127 = SmartBugs' convention for "main contract not found" (as Mythril and Conkas)
        echo "Contract '$CONTRACT' not found in $FILENAME"
        exit 127
    fi
    FILES="/tmp/evmlisa-solc/$CONTRACT.bin-runtime"
else
    # all contracts of the file; may be empty (interfaces only), handled after the loop
    FILES=$(ls /tmp/evmlisa-solc/*.bin-runtime 2>/dev/null)
fi

# 1. validate/normalize every contract and announce it. All PLAN lines come before any analysis,
#    so the parser can tell when a contract never got a result (e.g. container killed).
PLAN=""
INVALID=0
for F in $FILES; do
    NAME=$(basename "$F" .bin-runtime)
    "$BIN/prepare_bytecode.sh" "$F" "/tmp/evmlisa-in/$NAME.hex" "$NAME"
    case $? in
        0) echo "EVMLISA_PLAN $NAME"; PLAN="$PLAN $NAME" ;;
        2) echo "EVMLISA_NO_CODE $NAME" ;;      # interface or abstract contract
        *) INVALID=1 ;;                          # EVMLISA_ERROR already printed
    esac
done

# nothing to analyse: invalid contracts already printed a specific EVMLISA_ERROR, the generic
# file-level message is only for "all empty". Exit 1 so the task is not recorded as a clean run.
if [ -z "$PLAN" ]; then
    [ "$INVALID" -eq 0 ] && echo "EVMLISA_ERROR - no contract with runtime code"
    exit 1
fi

# 2. analyse one after the other; keep the most severe exit code (one rejected contract
#    makes the task exit 1: its result is incomplete)
WORST=$INVALID
for NAME in $PLAN; do
    "$BIN/run_evmlisa.sh" "/tmp/evmlisa-in/$NAME.hex" "$NAME" "$DEADLINE" "$OPTS"
    CODE=$?
    [ "$CODE" -gt "$WORST" ] && WORST=$CODE
done

# per-contract outcomes are in the EVMLISA_* lines; the exit code only tells SmartBugs that at
# least one step did not finish normally
exit $WORST
