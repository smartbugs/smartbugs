#!/usr/bin/env bash
# Integration tests of tools/evmlisa and tools/evmlisa-conservative in SmartBugs.
#
# Usage: run_tests.sh [path to SmartBugs]
#   default: the SmartBugs checkout these tests live in (tools/evmlisa/tests/integration), or
#   smartbugs-test next to the integration repository
#   1. in the integration repository: installs the tool folders (smartbugs-tool/install.sh)
#   2. runs SmartBugs for every run in expected.json ("runs"), both tools unless restricted;
#      old results of the same run id are deleted first, so only fresh results are checked
#   3. copies the raw SmartBugs results of exactly these runs to tests/integration/results/
#   4. checks them against expected.json and an input manifest (check.py) -> REPORT.md
#   5. reparses a copy of the results and compares it with the originals (reparse_check.py)
# Exit code: 1 if SmartBugs failed for a run, an integration check failed or a reparsed result differs.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
if [ -x "$REPO/smartbugs-tool/install.sh" ]; then
    SB="$(cd "${1:-$REPO/../smartbugs-test}" && pwd)"
    "$REPO/smartbugs-tool/install.sh" "$SB"
else
    # inside SmartBugs: REPO is tools/evmlisa, the tool folders are already in place
    SB="$(cd "${1:-$REPO/../..}" && pwd)"
fi

# runs from expected.json: "<runid>|<tools>|<options>|<file patterns>"
python3 - "$HERE/expected.json" > "$HERE/.runs" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
for runid, r in d["runs"].items():
    tools = " ".join(r.get("tools", ["evmlisa", "evmlisa-conservative"]))
    print(f"{runid}|{tools}|{' '.join(r['options'])}|{r['files']}")
EOF

cd "$SB"
STATUS=0
RUNS=""   # "<runid>:<tool>" pairs that this invocation produced
while IFS='|' read -r runid tools options patterns; do
    for t in $tools; do RUNS="$RUNS $runid:$t"; done
    for t in $tools; do rm -rf "$SB/results/$t/$runid"; done
    files=()
    # patterns are relative to tests/integration, or to SmartBugs with prefix "SB:";
    # SmartBugs expands the globs itself (paths may contain spaces, so no shell globbing here)
    set -f   # no shell globbing while splitting the pattern list
    for p in $patterns; do
        case "$p" in SB:*) files+=("$SB/${p#SB:}") ;; *) files+=("$HERE/$p") ;; esac
    done
    set +f
    echo "== $runid: $tools $options ($patterns)"
    # $tools and $options unquoted on purpose (lists); --timeout before $options so a run can override it
    rc=0
    ./smartbugs -t $tools -f "${files[@]}" --timeout 600 $options \
        --processes 8 --json --sarif --overwrite --runid "$runid" --quiet || rc=$?
    if [ "$rc" -ne 0 ]; then echo "   SmartBugs exit code $rc for $runid"; STATUS=1; fi
done < "$HERE/.runs"
rm -f "$HERE/.runs"

# keep the raw results (and the SmartBugs logs) of exactly these runs with the tests
rm -rf "$HERE/results"
mkdir -p "$HERE/results/logs"
for r in $RUNS; do
    runid="${r%%:*}"; t="${r##*:}"
    [ -d "$SB/results/$t/$runid" ] && mkdir -p "$HERE/results/$t" && cp -R "$SB/results/$t/$runid" "$HERE/results/$t/"
    cp "$SB/results/logs/$runid.log" "$HERE/results/logs/" 2>/dev/null || true
done

{ echo "tests dir:          $HERE"; echo "SmartBugs dir:      $SB"; "$REPO/tests/provenance.sh" "$SB"; } > "$HERE/results/PROVENANCE.txt"
SB="$SB" python3 "$HERE/check.py" || STATUS=1
# every result must come out of SmartBugs' reparse unchanged (result.json and result.sarif)
PYTHONPATH="$SB" "$SB/.venv/bin/python" "$HERE/reparse_check.py" "$HERE/results" || STATUS=1
# archive the raw results that back REPORT.md (results/ itself is not committed)
COPYFILE_DISABLE=1 tar -cJf "$HERE/results-raw.tar.xz" -C "$HERE" results
exit $STATUS
