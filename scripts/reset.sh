#!/usr/bin/env bash
# Put the demo back to its starting point between rehearsals.
#
#   scripts/reset.sh                         # instance_type -> t3.micro, discard open runs
#   scripts/reset.sh --ami <vulnerable_ami>  # also revert terraform.tfvars on the
#                                            # tracked branch (direct commit) and
#                                            # close leftover concert/* PRs
#
# The AMI revert commits straight to the tracked branch, which triggers a run;
# that run will be BLOCKED by the approved-amis policy (the vulnerable image is
# not approved, which is the point). To roll back for real, add the vulnerable
# AMI to approved_amis in ../bootstrap, apply bootstrap, confirm this run, then
# remove it again. See docs/runbook.md "Full reset".

source "$(dirname "$0")/lib/common.sh"
need_tools base64
need TFC_TOKEN TFC_ORG

REVERT_AMI=""
[[ "${1:-}" == --ami ]] && REVERT_AMI="${2:?--ami needs a value}"

WS=$(tfc_get_workspace "$TFC_WORKSPACE")
WS_ID=$(jq -r .id <<<"$WS")

step "Discard runs still waiting on a decision"
for id in $(tfc GET "/workspaces/$WS_ID/runs?page%5Bsize%5D=20" |
	jq -r '.data[] | select(.attributes.actions["is-discardable"]) | .id'); do
	tfc POST "/runs/$id/actions/discard" '{"comment":"reset between rehearsals"}' >/dev/null && ok "discarded $id"
done

step "instance_type -> t3.micro"
VAR_ID=$(tfc_find_var "$WS_ID" instance_type)
tfc_set_var "$WS_ID" "$VAR_ID" t3.micro
ok "set (takes effect on the next run)"

if [[ -n "$REVERT_AMI" ]]; then
	need GITHUB_TOKEN
	REPO=$(jq -r '.attributes["vcs-repo"].identifier' <<<"$WS")
	BASE=$(jq -r '.attributes["vcs-repo"].branch // empty' <<<"$WS")
	[[ -n "$BASE" ]] || BASE=$(gh_api GET "/repos/$REPO" | jq -r .default_branch)
	WORKDIR=$(jq -r '.attributes["working-directory"] // ""' <<<"$WS")
	TFVARS="${WORKDIR:+$WORKDIR/}terraform.tfvars"

	step "Delete leftover concert/* branches"
	for ref in $(gh_api GET "/repos/$REPO/git/matching-refs/heads/concert/" | jq -r '.[].ref'); do
		gh_api DELETE "/repos/$REPO/git/$ref" >/dev/null && ok "deleted ${ref#refs/heads/}"
	done

	step "Close leftover concert/* PRs"
	for n in $(gh_api GET "/repos/$REPO/pulls?state=open&per_page=50" | jq -r '.[] | select(.head.ref | startswith("concert/")) | .number'); do
		gh_api PATCH "/repos/$REPO/pulls/$n" '{"state":"closed"}' >/dev/null && ok "closed #$n"
	done

	step "Revert ami_id in $TFVARS on $BASE"
	FILE=$(gh_api GET "/repos/$REPO/contents/$TFVARS?ref=$BASE")
	OLD=$(jq -r .content <<<"$FILE" | base64 -d)
	NEW=$(sed -E "s/^([[:space:]]*ami_id[[:space:]]*=[[:space:]]*)\"[^\"]*\"/\1\"$REVERT_AMI\"/" <<<"$OLD")
	if [[ "$OLD" == "$NEW" ]]; then
		ok "already $REVERT_AMI"
	else
		gh_api PUT "/repos/$REPO/contents/$TFVARS" "$(jq -n --arg c "$(printf '%s\n' "$NEW" | base64 | tr -d '\n')" \
			--arg s "$(jq -r .sha <<<"$FILE")" --arg b "$BASE" \
			'{message: "Demo reset: restore vulnerable AMI", content: $c, sha: $s, branch: $b}')" >/dev/null
		ok "committed; see the note at the top of this script about the run it triggers"
	fi
fi
