#!/usr/bin/env bash
# Demo 1: Concert triggers a governed run.
#
#   scripts/demo1.sh m5.2xlarge     # first pass: blocked by policy
#   scripts/demo1.sh t3.small       # second pass: allowed, then applied
#
# Options (env):
#   VAR_KEY=instance_type   workspace variable to change
#   APPLY_MODE=api|ui|discard   skip the interactive apply prompt
#
# Exit codes: 0 applied, 2 blocked by policy, 3 discarded/other, 1 error.

source "$(dirname "$0")/lib/common.sh"
need_tools
need TFC_TOKEN TFC_ORG

VALUE="${1:?usage: demo1.sh <value>   e.g. demo1.sh m5.2xlarge}"
VAR_KEY="${VAR_KEY:-instance_type}"

step "1. Concert workflow triggered: $VAR_KEY = $VALUE"

step "2. Look up workspace '$TFC_WORKSPACE'"
WS_ID=$(tfc_get_workspace "$TFC_WORKSPACE" | jq -r '.id')
ok "workspace id $WS_ID"

step "3. Find and update the '$VAR_KEY' workspace variable"
VAR_ID=$(tfc_find_var "$WS_ID" "$VAR_KEY")
[[ -n "$VAR_ID" ]] || die "No workspace variable '$VAR_KEY' (run ../bootstrap first)"
tfc_set_var "$WS_ID" "$VAR_ID" "$VALUE"
ok "$VAR_KEY set to $VALUE"

step "4. Queue a run, naming Concert as the source"
RUN_ID=$(tfc_queue_run "$WS_ID" "Requested by IBM Concert: set $VAR_KEY = $VALUE")
ok "run $RUN_ID"
info "$(run_url "$RUN_ID")"

step "5. Wait for plan and policy checks"
STATUS=$(wait_run "$RUN_ID" decision)

step "6. Policy result"
if tfc_policy_report "$RUN_ID" && [[ "$STATUS" != errored && "$STATUS" != tf_policy_override ]]; then
	ok "all policies passed"
else
	fail "BLOCKED BY POLICY — HCP Terraform refused the change (run status: $STATUS)"
	info "Concert records the outcome and stops. Nothing was changed in the cloud."
	info "$(run_url "$RUN_ID")"
	exit 2
fi

case "$STATUS" in
planned_and_finished)
	ok "No changes needed ($VAR_KEY was already $VALUE)"
	exit 0
	;;
errored | canceled | force_canceled | discarded)
	die "Run ended as $STATUS before apply"
	;;
esac

step "7. Approval"
tfc_apply_gate "$RUN_ID"

step "8. Wait for the apply"
STATUS=$(wait_run "$RUN_ID" final)
if [[ "$STATUS" == applied ]]; then
	ok "APPLIED — Concert records the run URL and closes the loop"
	info "$(run_url "$RUN_ID")"
	exit 0
fi
warn "Run finished as $STATUS"
exit 3
