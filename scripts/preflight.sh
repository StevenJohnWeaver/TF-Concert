#!/usr/bin/env bash
# Run 30 minutes before the demo. Read-only: it changes nothing.

source "$(dirname "$0")/lib/common.sh"
need_tools
need TFC_TOKEN TFC_ORG
SHOW_CALLS=0
problems=0
bad() {
	fail "$*"
	problems=$((problems + 1))
}

step "HCP Terraform"
WS=$(tfc_get_workspace "$TFC_WORKSPACE") || die "Cannot read workspace $TFC_ORG/$TFC_WORKSPACE with this token"
WS_ID=$(jq -r .id <<<"$WS")
ok "workspace $TFC_WORKSPACE ($WS_ID)"
[[ $(jq -r '.attributes["auto-apply"]' <<<"$WS") == false ]] && ok "auto-apply is off" || bad "auto-apply is ON: Demo 1's approval beat will not happen"
[[ $(jq -r '.attributes.locked' <<<"$WS") == false ]] && ok "workspace unlocked" || bad "workspace is LOCKED"
REPO=$(jq -r '.attributes["vcs-repo"].identifier // empty' <<<"$WS")
[[ -n "$REPO" ]] && ok "VCS repo $REPO" || bad "workspace is not VCS-backed (Demo 2 needs it)"

VARS=$(tfc GET "/workspaces/$WS_ID/vars")
IT=$(jq -r '.data[] | select(.attributes.key=="instance_type") | .attributes.value' <<<"$VARS")
[[ -n "$IT" ]] && ok "instance_type variable = $IT" || bad "no instance_type workspace variable"
[[ "$IT" == t3.micro ]] || warn "instance_type is not t3.micro: run scripts/reset.sh for a clean start"
jq -e '.data[] | select(.attributes.key=="ami_id")' <<<"$VARS" >/dev/null &&
	bad "an ami_id WORKSPACE variable exists: it overrides terraform.tfvars and breaks Demo 2" || ok "no ami_id workspace variable"
jq -e '.data[] | select(.attributes.key=="TFC_AWS_PROVIDER_AUTH")' <<<"$VARS" >/dev/null &&
	ok "dynamic AWS credentials configured" || bad "TFC_AWS_PROVIDER_AUTH not set"

LAST=$(tfc GET "/workspaces/$WS_ID/runs?page%5Bsize%5D=5")
PENDING=$(jq -r '[.data[] | select(.attributes.status as $s | ["applied","errored","discarded","canceled","force_canceled","planned_and_finished","policy_soft_failed"] | index($s) | not)] | length' <<<"$LAST")
[[ "$PENDING" == 0 ]] && ok "no runs in flight" || bad "$PENDING run(s) still open: discard them so the demo runs aren't queued behind them"
LAST_STATUS=$(jq -r '.data[0].attributes.status // "none"' <<<"$LAST")
info "latest run: $LAST_STATUS"

step "GitHub"
if [[ -n "${GITHUB_TOKEN:-}" && -n "$REPO" ]]; then
	R=$(gh_api GET "/repos/$REPO") || bad "GitHub token cannot read $REPO"
	[[ $(jq -r '.permissions.push // false' <<<"${R:-null}") == true ]] && ok "token can push to $REPO" || bad "token cannot push to $REPO"
	OPEN=$(gh_api GET "/repos/$REPO/pulls?state=open&per_page=50" | jq '[.[] | select(.head.ref | startswith("concert/"))] | length')
	[[ "$OPEN" == 0 ]] && ok "no open concert/* PRs" || warn "$OPEN open concert/* PR(s) from earlier runs: close them"
	BRANCHES=$(gh_api GET "/repos/$REPO/git/matching-refs/heads/concert/" | jq -r '.[].ref | sub("^refs/heads/"; "")')
	if [[ -z "$BRANCHES" ]]; then
		ok "no leftover concert/* branches"
	else
		warn "leftover branch(es) from earlier runs: $(echo $BRANCHES). demo2.sh fails if it reuses one; delete them or use a new finding ID"
	fi
else
	warn "GITHUB_TOKEN not set: skipping (Demo 2 needs it)"
fi

step "Result"
if [[ "$problems" == 0 ]]; then ok "ready"; else
	fail "$problems problem(s)"
	exit 1
fi
