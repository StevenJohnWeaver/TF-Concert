#!/usr/bin/env bash
# Shared helpers for the demo scripts. Each function maps to one step that a
# Concert workflow performs, so the scripts double as the reference for
# building the workflows (see ../../concert/).
#
# Required env (put it in a .env file at the repo root; it is git-ignored):
#   TFC_TOKEN       HCP Terraform team token (bootstrap output concert_team_token)
#   TFC_ORG         HCP Terraform organization
#   TFC_WORKSPACE   workspace name (default concert-demo-app)
# Demo 2 also needs:
#   GITHUB_TOKEN    token with contents:write and pull_requests:write on the repo
# Optional:
#   TFC_ADDR        default https://app.terraform.io
#   GITHUB_API      default https://api.github.com
#   POLL_SECONDS    default 5
#   SHOW_CALLS      1 (default) prints each API call, handy on stage

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [[ -f "$REPO_ROOT/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "$REPO_ROOT/.env"
	set +a
fi

TFC_ADDR="${TFC_ADDR:-https://app.terraform.io}"
TFC_WORKSPACE="${TFC_WORKSPACE:-concert-demo-app}"
GITHUB_API="${GITHUB_API:-https://api.github.com}"
POLL_SECONDS="${POLL_SECONDS:-5}"
SHOW_CALLS="${SHOW_CALLS:-1}"

# ---------------------------------------------------------------- output ---

if [[ -t 1 ]]; then
	C_DIM=$'\e[2m' C_BOLD=$'\e[1m' C_RED=$'\e[31m' C_GRN=$'\e[32m' C_YEL=$'\e[33m' C_BLU=$'\e[34m' C_OFF=$'\e[0m'
else
	C_DIM='' C_BOLD='' C_RED='' C_GRN='' C_YEL='' C_BLU='' C_OFF=''
fi

step() { printf '\n%s==> %s%s\n' "$C_BOLD$C_BLU" "$*" "$C_OFF"; }
info() { printf '    %s\n' "$*"; }
ok() { printf '    %s✔ %s%s\n' "$C_GRN" "$*" "$C_OFF"; }
warn() { printf '    %s! %s%s\n' "$C_YEL" "$*" "$C_OFF"; }
fail() { printf '    %s✘ %s%s\n' "$C_RED" "$*" "$C_OFF"; }
die() {
	fail "$*"
	exit 1
}
call() { [[ "$SHOW_CALLS" == 1 ]] && printf '    %s%s%s\n' "$C_DIM" "$*" "$C_OFF" >&2 || true; }

need() {
	local v
	for v in "$@"; do
		[[ -n "${!v:-}" ]] || die "Set $v (see .env.example)"
	done
}

need_tools() {
	local t
	for t in curl jq "$@"; do
		command -v "$t" >/dev/null || die "Missing tool: $t"
	done
}

# ------------------------------------------------------------ HTTP layer ---

# tfc METHOD PATH [JSON_BODY]  -> response body on stdout
tfc() {
	local method="$1" path="$2" body="${3:-}" out code
	call "$method $TFC_ADDR/api/v2$path"
	out="$(mktemp)"
	code=$(curl -sS -o "$out" -w '%{http_code}' -X "$method" \
		-H "Authorization: Bearer $TFC_TOKEN" \
		-H "Content-Type: application/vnd.api+json" \
		${body:+--data "$body"} \
		"$TFC_ADDR/api/v2$path")
	if [[ "$code" -ge 400 ]]; then
		fail "HCP Terraform $method $path -> HTTP $code"
		jq -r '.errors[]? | "      \(.title // "") \(.detail // "")"' "$out" 2>/dev/null || cat "$out"
		rm -f "$out"
		return 1
	fi
	cat "$out"
	rm -f "$out"
}

# gh_api METHOD PATH [JSON_BODY]  -> response body on stdout
gh_api() {
	local method="$1" path="$2" body="${3:-}" out code
	call "$method $GITHUB_API$path"
	out="$(mktemp)"
	code=$(curl -sS -o "$out" -w '%{http_code}' -X "$method" \
		-H "Authorization: Bearer $GITHUB_TOKEN" \
		-H "Accept: application/vnd.github+json" \
		-H "X-GitHub-Api-Version: 2022-11-28" \
		${body:+--data "$body"} \
		"$GITHUB_API$path")
	if [[ "$code" -ge 400 ]]; then
		fail "GitHub $method $path -> HTTP $code"
		jq -r '.message // .' "$out" 2>/dev/null || cat "$out"
		rm -f "$out"
		return 1
	fi
	cat "$out"
	rm -f "$out"
}

# ------------------------------------------------- HCP Terraform steps ---

# Prints the workspace JSON (data object).
tfc_get_workspace() {
	tfc GET "/organizations/$TFC_ORG/workspaces/$1" | jq '.data'
}

# tfc_find_var WS_ID KEY  -> variable id
tfc_find_var() {
	tfc GET "/workspaces/$1/vars" |
		jq -r --arg k "$2" '.data[] | select(.attributes.key == $k) | .id' | head -1
}

# tfc_set_var WS_ID VAR_ID VALUE
tfc_set_var() {
	local body
	body=$(jq -n --arg id "$2" --arg v "$3" \
		'{data: {id: $id, type: "vars", attributes: {value: $v}}}')
	tfc PATCH "/workspaces/$1/vars/$2" "$body" >/dev/null
}

# tfc_queue_run WS_ID MESSAGE  -> run id
tfc_queue_run() {
	local body
	body=$(jq -n --arg ws "$1" --arg m "$2" '{data: {type: "runs",
		attributes: {message: $m},
		relationships: {workspace: {data: {type: "workspaces", id: $ws}}}}}')
	tfc POST "/runs" "$body" | jq -r '.data.id'
}

run_url() { echo "$TFC_ADDR/app/$TFC_ORG/workspaces/$TFC_WORKSPACE/runs/$1"; }

# Statuses where the run is finished for good.
TERMINAL_STATUSES=" applied errored discarded canceled force_canceled planned_and_finished planned_and_saved policy_soft_failed "
# Statuses where the run is waiting on a human decision other than a plain apply.
DECISION_STATUSES=" policy_override post_plan_awaiting_decision pre_apply_awaiting_decision "

# wait_run RUN_ID [until]  -> prints final status on stdout (progress on stderr)
#   until = "decision" (default): stop when the run is confirmable, needs a
#           decision, or is finished. This is the Demo 1/2 "plan + policy done" point.
#   until = "final": stop only on a terminal status (after apply).
# More robust than matching the status list in the speaker notes: with cost
# estimation or agent-based policy evaluation, the last pre-apply status may be
# cost_estimated or post_plan_completed, so we also stop on is-confirmable.
wait_run() {
	local run_id="$1" mode="${2:-decision}" json status confirmable last=""
	while :; do
		json=$(SHOW_CALLS=0 tfc GET "/runs/$run_id")
		status=$(jq -r '.data.attributes.status' <<<"$json")
		confirmable=$(jq -r '.data.attributes.actions["is-confirmable"]' <<<"$json")
		if [[ "$status" != "$last" ]]; then
			info "status: $status" >&2
			last="$status"
		fi
		[[ "$TERMINAL_STATUSES" == *" $status "* ]] && break
		if [[ "$mode" == decision ]]; then
			[[ "$confirmable" == true ]] && break
			[[ "$DECISION_STATUSES" == *" $status "* ]] && break
		fi
		sleep "$POLL_SECONDS"
	done
	echo "$status"
}

# Prints a one-line policy summary per failed/passed policy and returns
# 0 if every policy passed, 1 if anything failed. Handles both legacy Sentinel
# policy checks and agent-based policy evaluations (OPA, or Sentinel with
# agent_enabled = true, which is what ../bootstrap configures).
tfc_policy_report() {
	local run_id="$1" failed=0 pc eval_ids id stage
	# Legacy Sentinel policy checks
	pc=$(SHOW_CALLS=0 tfc GET "/runs/$run_id/policy-checks" || echo '{"data":[]}')
	while read -r id; do
		[[ -z "$id" ]] && continue
		local st
		st=$(jq -r --arg id "$id" '.data[] | select(.id==$id) | .attributes.status' <<<"$pc")
		info "policy check $id: $st"
		[[ "$st" == passed ]] || failed=1
		SHOW_CALLS=0 tfc GET "/policy-checks/$id/output" 2>/dev/null | sed 's/^/      /' || true
	done < <(jq -r '.data[]?.id' <<<"$pc")

	# Agent-based policy evaluations. Same three calls as the native Concert
	# blocks: "List the Task Stages in a Run" -> "List Policy Evaluations in the
	# Task Stage" -> "List Policy Outcomes".
	local stage_ids
	stage_ids=$(SHOW_CALLS=0 tfc GET "/runs/$run_id/task-stages" | jq -r '.data[]?.id' || true)
	for stage in $stage_ids; do
		eval_ids=$(SHOW_CALLS=0 tfc GET "/task-stages/$stage/policy-evaluations" | jq -r '.data[]?.id' || true)
		for id in $eval_ids; do
			local outcomes
			outcomes=$(SHOW_CALLS=0 tfc GET "/policy-evaluations/$id/policy-set-outcomes")
			while IFS=$'\t' read -r pset name status desc; do
				if [[ "$status" == passed ]]; then
					ok "$pset / $name: passed"
				else
					fail "$pset / $name: $status${desc:+ — $desc}"
					failed=1
				fi
			done < <(jq -r '.data[] | .attributes as $a | $a.outcomes[]? |
				[$a["policy-set-name"], .policy_name, .status, (.description // "")] | @tsv' <<<"$outcomes")
		done
	done
	return "$failed"
}

# Interactive apply gate shared by both demos.
# APPLY_MODE env can preselect: api | ui | discard
tfc_apply_gate() {
	local run_id="$1" choice="${APPLY_MODE:-}"
	if [[ -z "$choice" ]]; then
		printf '\n    Plan and policy checks passed. Apply how?\n'
		printf '      [u] a human confirms in the HCP Terraform UI (default)\n'
		printf '      [a] Concert confirms through the API (after its own approval step)\n'
		printf '      [d] discard the run\n    > '
		read -r choice
	fi
	case "${choice:-u}" in
	a | api)
		step "Concert confirms the apply"
		tfc POST "/runs/$run_id/actions/apply" \
			"$(jq -n '{comment: "Approved in IBM Concert workflow"}')" >/dev/null
		ok "apply confirmed"
		;;
	d | discard)
		step "Discarding the run"
		tfc POST "/runs/$run_id/actions/discard" \
			"$(jq -n '{comment: "Declined in IBM Concert workflow"}')" >/dev/null
		;;
	*)
		info "Waiting for someone to click 'Confirm & apply' at:"
		info "$(run_url "$run_id")"
		;;
	esac
}
