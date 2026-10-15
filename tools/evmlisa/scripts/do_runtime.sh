#!/bin/sh
# SmartBugs entrypoint for runtime bytecode (*.rt.hex).
# Usage: do_runtime.sh <file> <timeout> <bin> <evmlisa options>
# (SmartBugs itself already passes only the first line of the file, without a leading "0x".)

FILENAME="$1"
TIMEOUT="$2"
BIN="$3"
OPTS="$4"

mkdir -p /output /tmp/evmlisa-in || { echo "EVMLISA_ERROR - cannot create work directories"; exit 1; }

# like Mythril: stop analysing at 90% of the SmartBugs timeout, so results can still be written
# before SmartBugs kills the container (TIMEOUT 0 = no --timeout given = no deadline)
DEADLINE=0
if [ "$TIMEOUT" -gt 0 ]; then
    DEADLINE=$(( $(date +%s) + (TIMEOUT * 9 + 9) / 10 ))
fi

# The name is only a label (SmartBugs knows the file), but it is used in the EVMLISA_* lines
# and in /output/<name>.*: keep it a single safe token (a space would split the protocol line).
NAME=$(basename "$FILENAME")
NAME="${NAME%.hex}"
NAME="${NAME%.rt}"
NAME=$(printf '%s' "$NAME" | tr -c 'A-Za-z0-9._-' '_')
case "$NAME" in ''|-) NAME=contract ;; esac   # "-" is the parser's "whole file" marker

"$BIN/prepare_bytecode.sh" "$FILENAME" "/tmp/evmlisa-in/$NAME.hex" "$NAME"
case $? in
    0) ;;
    # unlike Solidity mode, an empty file here means nothing to analyse: an error, not an info
    2) echo "EVMLISA_ERROR $NAME empty bytecode"; exit 1 ;;
    *) exit 1 ;;   # EVMLISA_ERROR already printed
esac

# announced before running: the parser requires a result for every planned contract
echo "EVMLISA_PLAN $NAME"
"$BIN/run_evmlisa.sh" "/tmp/evmlisa-in/$NAME.hex" "$NAME" "$DEADLINE" "$OPTS"
