#!/usr/bin/env bash
# Runs both demos end to end against tests/mock_api.py. No accounts needed.
#   tests/rehearse_offline.sh
set -uo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-8765}"
python3 tests/mock_api.py "$PORT" &
MOCK=$!
trap 'kill $MOCK 2>/dev/null' EXIT
sleep 1

export TFC_ADDR="http://127.0.0.1:$PORT" GITHUB_API="http://127.0.0.1:$PORT/gh"
export TFC_ORG=demo-org TFC_WORKSPACE=concert-demo-app TFC_TOKEN=mock GITHUB_TOKEN=mock
export POLL_SECONDS=0.2 APPLY_MODE=api MERGE_MODE=api
results=()
expect() { # expected_exit description cmd...
	local want="$1" desc="$2"
	shift 2
	"$@" </dev/null
	local got=$?
	if [[ "$got" == "$want" ]]; then results+=("PASS  $desc (exit $got)"); else results+=("FAIL  $desc (exit $got, wanted $want)"); fi
}

expect 0 "bootstrap outputs (sensitive values via API)" env BOOTSTRAP_TOKEN=mock scripts/bootstrap-outputs.sh
expect 0 "preflight" scripts/preflight.sh
expect 2 "Demo 1 pass 1: m5.2xlarge blocked by policy" scripts/demo1.sh m5.2xlarge
expect 0 "Demo 1 pass 2: t3.small applied" scripts/demo1.sh t3.small
expect 2 "Demo 2 failure beat: unapproved AMI fails the PR check" scripts/demo2.sh ami-typo CVE-2026-0001
expect 0 "Demo 2: patched AMI remediated" scripts/demo2.sh ami-patched CVE-2026-0002
expect 0 "reset" scripts/reset.sh

# The Concert workflow JSON, run by tests/run_workflow.mjs against the same mock
wf() { # expected_outcome description inputs...
	local want="$1" desc="$2"
	shift 2
	local got
	got=$(node tests/run_workflow.mjs concert/workflows/Concert_HCP_Terraform_Demo1.json "$TFC_ADDR" \
		tfc_auth=mock org="$TFC_ORG" poll_seconds=0 "$@" 2>&1 | jq -r '.outputs.outcome // .error')
	if [[ "$got" == "$want" ]]; then results+=("PASS  $desc ($got)"); else results+=("FAIL  $desc (got: $got, wanted $want)"); fi
}
if command -v node >/dev/null; then
	wf blocked_by_policy "Concert workflow Demo 1: m5.2xlarge blocked" variable_value=m5.2xlarge
	wf applied "Concert workflow Demo 1: t3.medium applied via API" variable_value=t3.medium apply_via=api
	wf no_changes "Concert workflow Demo 1: same value again, no changes" variable_value=t3.medium
else
	results+=("SKIP  Concert workflow checks (node not installed)")
fi

printf '\n%s\n' "${results[@]}"
! printf '%s\n' "${results[@]}" | grep -q '^FAIL'
