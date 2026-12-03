#!/usr/bin/env bash
# Demo 2: from a Concert Protect finding to a governed fix.
#
#   scripts/demo2.sh <new_ami_id> [finding_id]
#
# Env:
#   FINDING_URL       link to the finding in Concert (goes in the PR body)
#   INSTANCE_ID       if set and the aws CLI is present, the owning workspace is
#                     read from the instance's tfc_workspace tag (as Concert
#                     would read it from the asset); otherwise TFC_WORKSPACE is used
#   MERGE_MODE=wait|api   wait (default) for a reviewer to merge in GitHub, or
#                     merge through the API (solo rehearsals only)
#   APPLY_MODE=api|ui|discard   as in demo1.sh
#   CONCERT_CALLBACK_URL  optional: POST the remediation result here (e.g. a
#                     Concert workflow endpoint). Printed instead if unset.
#
# Exit codes: 0 remediated, 2 PR check failed (policy), 3 not merged / not applied, 1 error.

source "$(dirname "$0")/lib/common.sh"
need_tools base64
need TFC_TOKEN TFC_ORG GITHUB_TOKEN

NEW_AMI="${1:?usage: demo2.sh <new_ami_id> [finding_id]}"
FINDING_ID="${2:-${FINDING_ID:-CVE-DEMO-$(date +%Y%m%d%H%M)}}"
FINDING_URL="${FINDING_URL:-}"
MERGE_MODE="${MERGE_MODE:-wait}"
SAFE_ID=$(tr -c 'A-Za-z0-9._-' '-' <<<"$FINDING_ID" | sed 's/-*$//')
BRANCH="concert/fix-$SAFE_ID"

step "1. Concert Protect finding $FINDING_ID: instances on a vulnerable AMI"

step "2. Find the owning workspace from the tfc_workspace tag"
if [[ -n "${INSTANCE_ID:-}" ]] && command -v aws >/dev/null; then
	TAG_WS=$(aws ec2 describe-tags \
		--filters "Name=resource-id,Values=$INSTANCE_ID" "Name=key,Values=tfc_workspace" \
		--query 'Tags[0].Value' --output text)
	[[ -n "$TAG_WS" && "$TAG_WS" != None ]] || die "$INSTANCE_ID has no tfc_workspace tag"
	TFC_WORKSPACE="$TAG_WS"
	ok "$INSTANCE_ID is owned by workspace $TFC_WORKSPACE"
else
	info "(using TFC_WORKSPACE=$TFC_WORKSPACE; set INSTANCE_ID to read it from the tag)"
fi

step "3. Read the workspace's linked repo from HCP Terraform"
WS=$(tfc_get_workspace "$TFC_WORKSPACE")
WS_ID=$(jq -r '.id' <<<"$WS")
REPO=$(jq -r '.attributes["vcs-repo"].identifier // empty' <<<"$WS")
BASE=$(jq -r '.attributes["vcs-repo"].branch // empty' <<<"$WS")
WORKDIR=$(jq -r '.attributes["working-directory"] // ""' <<<"$WS")
[[ -n "$REPO" ]] || die "Workspace $TFC_WORKSPACE is not VCS-backed"
if [[ -z "$BASE" ]]; then
	BASE=$(gh_api GET "/repos/$REPO" | jq -r '.default_branch')
fi
TFVARS="${WORKDIR:+$WORKDIR/}terraform.tfvars"
ok "$REPO @ $BASE, file $TFVARS"

step "4a. Get the base commit"
BASE_SHA=$(gh_api GET "/repos/$REPO/git/ref/heads/$BASE" | jq -r '.object.sha')
ok "$BASE_SHA"

step "4b. Create branch $BRANCH"
gh_api POST "/repos/$REPO/git/refs" \
	"$(jq -n --arg r "refs/heads/$BRANCH" --arg s "$BASE_SHA" '{ref: $r, sha: $s}')" >/dev/null
ok "branch created"

step "4c. Commit the new ami_id"
FILE=$(gh_api GET "/repos/$REPO/contents/$TFVARS?ref=$BRANCH")
FILE_SHA=$(jq -r '.sha' <<<"$FILE")
OLD_CONTENT=$(jq -r '.content' <<<"$FILE" | base64 -d)
OLD_AMI=$(sed -nE 's/^[[:space:]]*ami_id[[:space:]]*=[[:space:]]*"([^"]*)".*/\1/p' <<<"$OLD_CONTENT" | head -1)
[[ -n "$OLD_AMI" ]] || die "No ami_id = \"...\" line in $TFVARS"
[[ "$OLD_AMI" != "$NEW_AMI" ]] || die "$TFVARS already uses $NEW_AMI"
NEW_CONTENT=$(sed -E "s/^([[:space:]]*ami_id[[:space:]]*=[[:space:]]*)\"[^\"]*\"/\1\"$NEW_AMI\"/" <<<"$OLD_CONTENT")
MSG="Remediate $FINDING_ID: move app instances from $OLD_AMI to $NEW_AMI"
gh_api PUT "/repos/$REPO/contents/$TFVARS" "$(jq -n \
	--arg m "$MSG" --arg c "$(printf '%s\n' "$NEW_CONTENT" | base64 | tr -d '\n')" \
	--arg s "$FILE_SHA" --arg b "$BRANCH" \
	'{message: $m, content: $c, sha: $s, branch: $b}')" >/dev/null
ok "ami_id: $OLD_AMI -> $NEW_AMI"

step "4d. Open the pull request"
BODY=$(
	cat <<EOF
**Opened by IBM Concert** to remediate finding \`$FINDING_ID\`${FINDING_URL:+ ([view in Concert]($FINDING_URL))}.

| | |
|---|---|
| Finding | Instances built from \`$OLD_AMI\` carry a critical CVE |
| Fix | Move \`ami_id\` to the patched image \`$NEW_AMI\` |
| Owning workspace | \`$TFC_ORG/$TFC_WORKSPACE\` (from the \`tfc_workspace\` tag) |

HCP Terraform will post a speculative plan and the policy check result on this PR.
Merging triggers the governed apply in the workspace.
EOF
)
PR=$(gh_api POST "/repos/$REPO/pulls" "$(jq -n \
	--arg t "[Concert] $MSG" --arg h "$BRANCH" --arg b "$BASE" --arg body "$BODY" \
	'{title: $t, head: $h, base: $b, body: $body}')")
PR_NUM=$(jq -r '.number' <<<"$PR")
PR_URL=$(jq -r '.html_url' <<<"$PR")
HEAD_SHA=$(jq -r '.head.sha' <<<"$PR")
ok "PR #$PR_NUM  $PR_URL"

step "5. Wait for HCP Terraform's speculative plan + policy check on the PR"
# HCP Terraform reports on the PR head commit as a commit status (or a check
# run), named either
#   Terraform Cloud/<org>/<workspace>      (one workspace on the repo), or
#   Terraform Cloud/<org>/repo-id-<id>     (aggregated: several workspaces on
#                                           the repo, as in this kit)
# Prefer the workspace's own; otherwise take HCP Terraform's aggregated one.
last=""
deadline=$((SECONDS + 1800))
while :; do
	ST=$(SHOW_CALLS=0 gh_api GET "/repos/$REPO/commits/$HEAD_SHA/check-runs" |
		jq -c --arg suffix "/$TFC_ORG/$TFC_WORKSPACE" --arg org "$TFC_ORG" '
			([.check_runs[]? | select(.name | endswith($suffix))][0] //
			 [.check_runs[]? | select(.name | test("^(Terraform Cloud|HCP Terraform)/" + $org + "/repo-id-"))][0])
			| if . == null then empty else {
				state: (if .status != "completed" then "pending"
				        elif .conclusion == "success" or .conclusion == "neutral" then "success"
				        else "failure" end),
				description: (.output.title // .output.summary // .conclusion // .status // ""),
				target_url: (.details_url // .html_url // "")
			} end')
	if [[ -z "$ST" ]]; then
		ST=$(SHOW_CALLS=0 gh_api GET "/repos/$REPO/commits/$HEAD_SHA/status" |
			jq -c --arg suffix "/$TFC_ORG/$TFC_WORKSPACE" --arg org "$TFC_ORG" \
				'[.statuses[] | select(.context | endswith($suffix))][0] //
				 [.statuses[] | select(.context | test("^(Terraform Cloud|HCP Terraform)/" + $org + "/repo-id-"))][0] // {}')
	fi
	state=$(jq -r '.state // "waiting"' <<<"$ST")
	[[ "$state" == error ]] && state=failure
	if [[ "$state" != "$last" ]]; then
		info "check: $state $(jq -r '.description // ""' <<<"$ST")"
		last="$state"
	fi
	[[ "$state" == success || "$state" == failure ]] && break
	if ((SECONDS > deadline)); then
		die "No HCP Terraform check on the PR after 30 minutes. Is the workspace VCS-connected and are speculative plans on?"
	fi
	sleep "$POLL_SECONDS"
done
info "$(jq -r '.target_url // ""' <<<"$ST")"
if [[ "$state" != success ]]; then
	fail "PR check failed — HCP Terraform will not let this change ship as is"
	info "Concert leaves the finding open and flags the PR for a human."
	exit 2
fi
ok "speculative plan and policies passed"

step "6. Review and merge"
if [[ "$MERGE_MODE" == api ]]; then
	gh_api PUT "/repos/$REPO/pulls/$PR_NUM/merge" \
		"$(jq -n --arg t "$MSG" '{merge_method: "squash", commit_title: $t}')" >/dev/null
	ok "merged through the API (rehearsal mode)"
else
	info "Waiting for a reviewer to merge $PR_URL"
fi
while :; do
	P=$(SHOW_CALLS=0 gh_api GET "/repos/$REPO/pulls/$PR_NUM")
	[[ $(jq -r '.merged' <<<"$P") == true ]] && break
	[[ $(jq -r '.state' <<<"$P") == closed ]] && {
		warn "PR closed without merging"
		exit 3
	}
	sleep "$POLL_SECONDS"
done
MERGE_SHA=$(jq -r '.merge_commit_sha' <<<"$P")
ok "merged as $MERGE_SHA"

step "7. Find the workspace run for the merge commit"
# Match on the merge commit SHA with the API's search[commit] filter (the same
# input the native Concert block "List Runs in a Workspace" exposes), rather
# than "newest run", so an unrelated run can't be picked up.
RUN_ID=""
for _ in $(seq 1 60); do
	RUN_ID=$(SHOW_CALLS=0 tfc GET "/workspaces/$WS_ID/runs?search%5Bcommit%5D=$MERGE_SHA" |
		jq -r '.data[0].id // empty')
	[[ -n "$RUN_ID" ]] && break
	sleep "$POLL_SECONDS"
done
[[ -n "$RUN_ID" ]] || die "No run for $MERGE_SHA after $((60 * POLL_SECONDS))s"
ok "run $RUN_ID"
info "$(run_url "$RUN_ID")"

STATUS=$(wait_run "$RUN_ID" decision)
if ! tfc_policy_report "$RUN_ID" || [[ "$STATUS" == errored ]]; then
	die "Run $STATUS — policy or plan failure after merge"
fi
if [[ "$STATUS" != applied ]]; then
	tfc_apply_gate "$RUN_ID"
	STATUS=$(wait_run "$RUN_ID" final)
fi
[[ "$STATUS" == applied ]] || {
	warn "Run finished as $STATUS"
	exit 3
}
ok "APPLIED"

step "8. Concert marks the finding remediated"
RESULT=$(jq -n --arg f "$FINDING_ID" --arg pr "$PR_URL" --arg run "$(run_url "$RUN_ID")" \
	--arg old "$OLD_AMI" --arg new "$NEW_AMI" --arg ws "$TFC_ORG/$TFC_WORKSPACE" \
	'{finding_id: $f, status: "remediated", workspace: $ws, from_ami: $old, to_ami: $new, pull_request: $pr, run: $run}')
if [[ -n "${CONCERT_CALLBACK_URL:-}" ]]; then
	call "POST $CONCERT_CALLBACK_URL"
	curl -sS --fail-with-body -X POST -H "Content-Type: application/json" \
		${CONCERT_CALLBACK_TOKEN:+-H "Authorization: Bearer $CONCERT_CALLBACK_TOKEN"} \
		--data "$RESULT" "$CONCERT_CALLBACK_URL" >/dev/null
	ok "sent to Concert"
else
	info "Would send to Concert (set CONCERT_CALLBACK_URL):"
	jq . <<<"$RESULT" | sed 's/^/      /'
fi
ok "Insight to action in one loop."
