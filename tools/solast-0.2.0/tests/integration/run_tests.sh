#!/usr/bin/env bash
# Integration tests of tools/solast-0.2.0 (and its alias tools/solast) in SmartBugs.
#
# Usage: run_tests.sh [path to SmartBugs]
#   default: smartbugs-test next to the integration repository, or the SmartBugs checkout these tests live in
#   (tools/solast-0.2.0/tests/integration)
#   1. in the integration repository only: checks that findings.yaml and parser.FINDINGS match the image
#      (scripts/gen_findings.py --check) and installs the tool folders (smartbugs-tool/install.sh)
#   2. runs SmartBugs for every run in expected.json ("runs"); old results of the same run id are
#      deleted first, so only fresh results are checked; a run may name its tool ("tool": "solast" = the
#      alias), the results are under results/solast-0.2.0/ either way because SmartBugs resolves the alias
#   3. copies the raw SmartBugs results of exactly these runs to results/ next to this script
#   4. reparses a copy of these results (SmartBugs' ./reparse --sarif) and compares it with them
#      (reparse_check.py); the outcome is one line of results/PROVENANCE.txt
#   5. records the sha256 of every input (results/INPUTS.sha256), then checks the results against
#      expected.json, the input manifest and the recorded hashes (check.py) -> REPORT.md
# Exit code: 1 if a step failed, SmartBugs failed for a run, the reparsed results differ, or an integration
# check failed.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
TOOL=solast-0.2.0
if [ -x "$REPO/smartbugs-tool/install.sh" ]; then
    SB="$(cd "${1:-$REPO/../smartbugs-test}" && pwd)"
    python3 "$REPO/scripts/gen_findings.py" --check
    "$REPO/smartbugs-tool/install.sh" "$SB"
else
    # inside SmartBugs: REPO is tools/solast-0.2.0, the tool folders are already in place
    SB="$(cd "${1:-$REPO/../..}" && pwd)"
fi

# runs from expected.json: "<runid>|<tool>|<options>|<file patterns>"
python3 - "$HERE/expected.json" > "$HERE/.runs" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
for runid, r in d["runs"].items():
    print(f"{runid}|{r.get('tool', 'solast-0.2.0')}|{' '.join(r['options'])}|{r['files']}")
EOF

cd "$SB"
STATUS=0
RUNS=""
while IFS='|' read -r runid tool options patterns; do
    RUNS="$RUNS $runid"
    rm -rf "$SB/results/$TOOL/$runid"
    files=()
    set -f   # SmartBugs expands the globs itself (paths may contain spaces)
    for p in $patterns; do
        case "$p" in SB:*) files+=("$SB/${p#SB:}") ;; *) files+=("$HERE/$p") ;; esac
    done
    set +f
    echo "== $runid: -t $tool $options ($patterns)"
    rc=0
    # --timeout before $options so a run can override it; $options unquoted on purpose (a list)
    ./smartbugs -t "$tool" -f "${files[@]}" --timeout 600 $options \
        --processes 8 --json --sarif --overwrite --runid "$runid" --quiet || rc=$?
    if [ "$rc" -ne 0 ]; then echo "   SmartBugs exit code $rc for $runid"; STATUS=1; fi
done < "$HERE/.runs"
rm -f "$HERE/.runs"

rm -rf "$HERE/results"
mkdir -p "$HERE/results/logs" "$HERE/results/$TOOL"
for runid in $RUNS; do
    [ -d "$SB/results/$TOOL/$runid" ] && cp -R "$SB/results/$TOOL/$runid" "$HERE/results/$TOOL/"
    cp "$SB/results/logs/$runid.log" "$HERE/results/logs/" 2>/dev/null || true
done

# reparse a copy: the archived log and output of every task must give the same result.json and SARIF again.
# The copy is in the system's temp folder: ./reparse passes its arguments unquoted, a path with a space breaks it
REPARSED="$(mktemp -d)"
cp -R "$HERE/results/$TOOL" "$REPARSED/"
"$SB/reparse" --sarif --processes 8 "$REPARSED/$TOOL" || STATUS=1
REPARSE_OUT="$(python3 "$HERE/reparse_check.py" "$HERE/results/$TOOL" "$REPARSED/$TOOL")" || STATUS=1
echo "$REPARSE_OUT"
rm -rf "$REPARSED"

{ echo "tests dir:          $HERE"; echo "SmartBugs dir:      $SB"; "$REPO/tests/provenance.sh" "$SB"
  echo "$REPARSE_OUT" | head -1; } > "$HERE/results/PROVENANCE.txt"
SB="$SB" python3 "$HERE/check.py" --record-inputs    # sha256 of every input -> results/INPUTS.sha256
SB="$SB" python3 "$HERE/check.py" || STATUS=1
COPYFILE_DISABLE=1 tar -cJf "$HERE/results-raw.tar.xz" -C "$HERE" results
exit $STATUS
