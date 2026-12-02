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
# Load .env, but let variables already set in the environment win, so
# `TFC_ORG=x scripts/...` overrides what .env says.
if [[ -f "$REPO_ROOT/.env" ]]; then
	_preset_env=$(export -p)
	set -a
	# shellcheck disable=SC1091
	source "$REPO_ROOT/.env"
	set +a
	eval "$_preset_env"
	unset _preset_env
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
		fail "HCP Terraform $method $path -> HTTP $code" >&2
		{ jq -r '.errors[]? | "      \(.title // "") \(.detail // "")"' "$out" 2>/dev/null || cat "$out"; } >&2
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
		fail "GitHub $method $path -> HTTP $code" >&2
		{ jq -r '.message // .' "$out" 2>/dev/null || cat "$out"; } >&2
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
DECISION_STATUSES=" tf_policy_override policy_override post_plan_awaiting_decision pre_apply_awaiting_decision "

# wait_run RUN_ID [until]  -> prints final status on stdout (progress on stderr)
#   until = "decision" (default): stop when the run is confirmable, needs a
#           decision, or is finished. This is the Demo 1/2 "plan + policy done" point.
#   until = "final": stop only on a terminal status (after apply).
# More robust than matching a list of status names: depending on which stages
# run (Terraform policy, cost estimation, run tasks), the last pre-apply status
# may be tf_policy_checked, cost_estimated or post_plan_completed, so we also
# stop on is-confirmable. A mandatory Terraform policy failure ends the run as
# errored; a mandatory_overridable one pauses it in tf_policy_override.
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
			# "Confirmable" can show up while the Plan-stage Terraform policy
			# evaluation is still running; wait for it to finish first.
			if [[ "$confirmable" == true ]] && ! tf_policy_plan_pending "$run_id"; then
				break
			fi
			[[ "$DECISION_STATUSES" == *" $status "* ]] && break
		fi
		sleep "$POLL_SECONDS"
	done
	echo "$status"
}

# Succeeds if an Init- or Plan-stage Terraform policy evaluation hasn't
# finished yet. (The Apply-stage one is pending until the apply, by design.)
tf_policy_plan_pending() {
	local n
	n=$(SHOW_CALLS=0 tfc GET "/runs/$1/tf-policy-evaluations" 2>/dev/null |
		jq '[.data[]? | select(.attributes["stage-type"] != "Apply")
			| select(.attributes.status as $s | ["pending","queued","running"] | index($s))] | length' 2>/dev/null || echo 0)
	[[ "${n:-0}" -gt 0 ]]
}

# Prints a policy summary for the run and returns 0 if every Terraform policy
# (tfpolicy) evaluation passed, 1 if anything failed. Uses the Terraform policy
# evaluations API, which is separate from the Sentinel/OPA task-stage API:
#   GET /runs/{id}/tf-policy-evaluations
#   GET /tf-policy-evaluations/{id}/tf-policy-set-outcomes
#   then each outcome's policy-set-result-url for policy names and messages.
tfc_policy_report() {
	local run_id="$1" failed=0 evals id status stage outcomes
	evals=$(SHOW_CALLS=0 tfc GET "/runs/$run_id/tf-policy-evaluations")
	if [[ $(jq '.data | length' <<<"$evals") == 0 ]]; then
		warn "no Terraform policy evaluations on this run (is the policy set attached?)"
		return 0
	fi
	while IFS=$'\t' read -r id status stage; do
		# Evaluations exist for every stage up front. Later stages (Apply) stay
		# pending until the run gets there, so only judge finished ones.
		case "$status" in
		passed | overridden) info "policy evaluation ($stage stage): $status" ;;
		failed | errored | awaiting_override)
			info "policy evaluation ($stage stage): $status"
			failed=1
			;;
		*)
			info "policy evaluation ($stage stage): $status (runs later)"
			continue
			;;
		esac
		outcomes=$(SHOW_CALLS=0 tfc GET "/tf-policy-evaluations/$id/tf-policy-set-outcomes")
		while IFS=$'\t' read -r pset passed mfail ofail afail errd url; do
			if [[ "$mfail" == 0 && "$ofail" == 0 && "$errd" == 0 ]]; then
				ok "$pset: $passed passed$([[ "$afail" != 0 ]] && echo ", $afail advisory failure(s)")"
			else
				fail "$pset: $mfail mandatory failure(s), $ofail overridable, $errd errored"
				failed=1
			fi
			# Full results (policy names + error messages). The URL expires after
			# 30 minutes and is on a separate HCP Terraform host.
			if [[ -n "$url" && "$url" != null ]]; then
				curl -sS --max-time 20 "$url" 2>/dev/null | jq -r '
					.[]? | select(.status != "passed") |
					"      \(.policy_name) [\(.enforcement_level)]: \(.status)" ,
					([.. | .error_message? // empty | strings] | unique[] | "        - \(.)")' 2>/dev/null || true
			fi
		done < <(jq -r '.data[] | .attributes as $a | $a["result-count"] as $c |
			[$a["policy-set-name"], ($c.passed // 0), ($c["mandatory-failed"] // 0), ($c["mandatory-overridable-failed"] // 0),
			 ($c["advisory-failed"] // 0), ($c.errored // 0), ($a["policy-set-result-url"] // "")] | @tsv' <<<"$outcomes")
	done < <(jq -r '.data[] | [.id, .attributes.status, .attributes["stage-type"]] | @tsv' <<<"$evals")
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
		# HCP Terraform can briefly refuse (HTTP 409) while the run moves between
		# post-plan stages, even though it already reports is-confirmable.
		local try
		for try in $(seq 1 12); do
			if tfc POST "/runs/$run_id/actions/apply" \
				"$(jq -n '{comment: "Approved in IBM Concert workflow"}')" >/dev/null 2>&1; then
				ok "apply confirmed"
				break
			fi
			[[ "$try" == 12 ]] && die "HCP Terraform still refuses the apply. Confirm it in the UI: $(run_url "$run_id")"
			info "run not ready to apply yet, retrying in 5s"
			sleep 5
		done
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
