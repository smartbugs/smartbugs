#!/bin/sh
# SmartBugs entrypoint for Solidity source (*.sol).
# Usage: do_solidity.sh <file> <timeout> <bin>
#
# SolAST parses the source itself (no solc; config.yaml has no "solc" key) and writes its NDJSON
# report to /output/findings.ndjson, which SmartBugs copies out ("output:" in config.yaml).
# SolAST's stderr (parse errors, internal errors, crashes) goes to SmartBugs' log unchanged; this
# script adds protocol lines for the parser: SOLAST_IMPORTS <n> (count_imports.js), SOLAST_EXIT <code> and
# SOLAST_REPORT <lines> <sha256> (of the report file, if SolAST wrote one).

FILENAME="$1"
TIMEOUT="$2"
BIN="$3"

mkdir -p /output || { echo "SolAST internal error: cannot create /output"; echo "SOLAST_EXIT 3"; exit 3; }

# SolAST analyses the file alone and says nothing about imports it cannot resolve: tell the parser.
# count_imports.js counts the import keywords with the image's own Solidity lexer
# (comments and strings excluded; 0 if the count fails)
IMPORTS=$(node "$BIN/count_imports.js" "$FILENAME" 2>/dev/null)
echo "SOLAST_IMPORTS ${IMPORTS:-0}"

# like Mythril and EVMLiSA: stop at 90 % of the SmartBugs timeout (rounded up), so the exit code still
# reaches the log before SmartBugs kills the container; for 2..10 s that rounding would give the whole
# allowance, so one second less; 1 s stays 1 s (nothing smaller); TIMEOUT 0 = no --timeout = no deadline
TIMEOUT_CMD=""
if [ "$TIMEOUT" -gt 0 ]; then
    DEADLINE=$(( (TIMEOUT * 9 + 9) / 10 ))
    [ "$DEADLINE" -ge "$TIMEOUT" ] && DEADLINE=$(( TIMEOUT - 1 ))
    [ "$DEADLINE" -lt 1 ] && DEADLINE=1
    TIMEOUT_CMD="timeout $DEADLINE"
fi

# --json: NDJSON, no "Discovered n file(s)" message; --output: report to a file, stderr stays clean
REPORT=/output/findings.ndjson
CMD="node $SOLAST_CLI scan --json --output $REPORT"
echo "${TIMEOUT_CMD:+$TIMEOUT_CMD }$CMD $FILENAME" >> "$BIN/log"   # SmartBugs stores $BIN/log as sb_bin_log in the task log
$TIMEOUT_CMD $CMD "$FILENAME"
CODE=$?
echo "SOLAST_EXIT $CODE"
# witness for the parser: line count and sha256 of the report as written here, so a report truncated or
# altered on its way out of the container (SmartBugs' copy of /output) does not pass as complete
if [ -f "$REPORT" ]; then
    echo "SOLAST_REPORT $(wc -l < "$REPORT" | tr -d ' ') $(sha256sum "$REPORT" | cut -c1-64)"
fi

# 126/127 ("node" not executable / not found) would be read by SmartBugs as its --main convention;
# the real code is in the line above
case $CODE in 126|127) exit 3 ;; esac
exit $CODE
