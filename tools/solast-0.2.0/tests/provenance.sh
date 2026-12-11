#!/usr/bin/env bash
# Prints which code produced a test run: repo commit (+ uncommitted changes), checksum of the
# installed tool folders, SolAST image id, SmartBugs copy, time. Used by the test runners.
# The checksum covers the tool folders without solast-0.2.0/tests (where these tests live inside SmartBugs).
# Usage: tests/provenance.sh <path to SmartBugs used for the run>
REPO="$(cd "$(dirname "$0")/.." && pwd)"
SB="$1"
echo "date (UTC):         $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "repo commit:        $(git -C "$REPO" rev-parse HEAD 2>/dev/null) ($(git -C "$REPO" status --porcelain 2>/dev/null | wc -l | tr -d ' ') uncommitted changes)"
echo "tool folders sha256: $(cd "$SB/tools" && find solast-0.2.0 solast -type f -not -path 'solast-0.2.0/tests/*' -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1)"
echo "SolAST image:       $(docker image inspect smartbugs/solast:0.2.0 --format '{{.Id}} {{.Architecture}}' 2>/dev/null)"
echo "SmartBugs:          $SB ($(cd "$SB" && ./smartbugs --version 2>/dev/null | head -1))"
