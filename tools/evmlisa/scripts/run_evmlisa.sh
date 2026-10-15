#!/bin/sh
# Runs EVMLiSA on ONE runtime bytecode; shared by do_runtime.sh and do_solidity.sh.
#
# Usage: run_evmlisa.sh <hexfile> <name> <deadline> <evmlisa options>
#   hexfile   bytecode that is already normalized ("0x" + hex digits, no newline)
#   name      contract name (Solidity mode) or file name (runtime mode)
#   deadline  epoch seconds after which no analysis may run (0 = no limit)
#
# Raw EVMLiSA output is kept in /output/<name>.{log,json} (SmartBugs copies /output/ out,
# see "output:" in config.yaml). On stdout we print only lines the parser needs, because
# SmartBugs merges stdout and stderr and would otherwise see EVMLiSA's harmless
# "java.net.UnknownHostException" (log4j under --network none) as a crash:
#   EVMLISA_CONTRACT <name> exit=<code>
#   EVMLISA_WARNING <name> <warning text of a checker>
#   EVMLISA_TIMEOUT <name>
#   EVMLISA_ERROR <name> <message reported by EVMLiSA>
#   + the Java stack trace if EVMLiSA crashed

HEX="$1"
NAME="$2"
DEADLINE="$3"
OPTS="$4"

LOG="/output/$NAME.log"
JSON="/output/$NAME.json"

# DEADLINE is absolute: in Solidity mode all contracts of a file share one budget.
# Budget already used up: not started, reported like a timeout (124 = exit code of timeout).
TIMEOUT_CMD=""
if [ "$DEADLINE" -gt 0 ]; then
    REMAINING=$(( DEADLINE - $(date +%s) ))
    if [ "$REMAINING" -le 0 ]; then
        echo "EVMLISA_TIMEOUT $NAME"
        exit 124
    fi
    TIMEOUT_CMD="timeout $REMAINING"
fi

# $OPTS is unquoted on purpose (several options). --checker-all runs the three checkers in one pass.
# EVMLiSA writes its log (incl. warnings) to stdout and its JSON report to stderr.
$TIMEOUT_CMD java -jar "$EVMLISA_JAR" \
    --bytecode-path "$HEX" \
    --checker-all \
    $OPTS \
    --output-directory-path /tmp/evmlisa-out \
    > "$LOG" 2> "$JSON"
CODE=$?

echo "EVMLISA_CONTRACT $NAME exit=$CODE"

# checker warnings: strip ANSI colours, keep the message, prefix with the protocol tag.
# The JSON report has only counts; the pc of a warning exists only in these lines.
ESC=$(printf '\033')
sed "s/${ESC}\[[0-9;]*m//g" "$LOG" \
    | sed -n -E 's/^.*\[(ReentrancyChecker|TxOriginChecker|RandomnessDependencyChecker)\] (.*)$/\2/p' \
    | sed 's/ *$//' \
    | while IFS= read -r W; do echo "EVMLISA_WARNING $NAME $W"; done

# 124 = killed by timeout: the warnings above are still reported, the parser adds an error
if [ "$CODE" -eq 124 ]; then
    echo "EVMLISA_TIMEOUT $NAME"
elif grep -q '^{"error"' "$JSON"; then
    # EVMLiSA reports handled errors as {"error":"..."} on stderr
    echo "EVMLISA_ERROR $NAME $(sed -n 's/^{"error":"\(.*\)"}$/\1/p' "$JSON" | head -n 1)"
elif ! head -c 1 "$JSON" | grep -q '{'; then
    # no JSON report: crash, show the stack trace so SmartBugs records it as a fail
    cat "$JSON"
fi
# 126/127 from java/timeout ("not executable"/"not found") would be read by SmartBugs as its
# --main convention (127); the real code is in the EVMLISA_CONTRACT line above
case $CODE in 126|127) exit 2 ;; esac
exit $CODE
