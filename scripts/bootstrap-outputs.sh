#!/usr/bin/env bash
# Reads the bootstrap workspace's outputs from HCP Terraform, including the
# sensitive ones the UI won't show (the Concert team token and Concert's AWS
# secret key).
#
#   BOOTSTRAP_TOKEN=<owner token> TFC_ORG=<org> scripts/bootstrap-outputs.sh
#
# BOOTSTRAP_TOKEN must be able to read state outputs of the bootstrap
# workspace (e.g. the same owner token you gave the bootstrap as TFE_TOKEN).
# It is NOT the Concert team token, which can only see concert-demo-app.
#
# Options (env):
#   BOOTSTRAP_WORKSPACE   default concert-demo-bootstrap
#   WRITE_ENV=1           also write TFC_TOKEN (the team token) into .env
#
# How: GET /workspaces/{id}/current-state-version-outputs returns null for
# sensitive values, so each sensitive output is fetched again by ID with
# GET /state-version-outputs/{id}, which returns the value.

source "$(dirname "$0")/lib/common.sh"
need_tools
need TFC_ORG
BOOTSTRAP_TOKEN="${BOOTSTRAP_TOKEN:-${TFE_TOKEN:-}}"
[[ -n "$BOOTSTRAP_TOKEN" ]] || die "Set BOOTSTRAP_TOKEN (an owner token that can read the bootstrap workspace's state)"
BOOTSTRAP_WORKSPACE="${BOOTSTRAP_WORKSPACE:-concert-demo-bootstrap}"
SHOW_CALLS=0
TFC_TOKEN="$BOOTSTRAP_TOKEN" # tfc() authenticates with TFC_TOKEN

WS_ID=$(tfc_get_workspace "$BOOTSTRAP_WORKSPACE" | jq -r .id)
OUTS=$(tfc GET "/workspaces/$WS_ID/current-state-version-outputs")
[[ $(jq '.data | length' <<<"$OUTS") -gt 0 ]] || die "No outputs yet. Has the bootstrap workspace applied successfully?"

# value NAME -> prints the output's value (raw string, or JSON for objects)
value() {
	local id sensitive v
	id=$(jq -r --arg n "$1" '.data[] | select(.attributes.name == $n) | .id' <<<"$OUTS")
	[[ -n "$id" ]] || return 0
	sensitive=$(jq -r --arg n "$1" '.data[] | select(.attributes.name == $n) | .attributes.sensitive' <<<"$OUTS")
	if [[ "$sensitive" == true ]]; then
		v=$(tfc GET "/state-version-outputs/$id" | jq '.data.attributes.value')
	else
		v=$(jq --arg n "$1" '.data[] | select(.attributes.name == $n) | .attributes.value' <<<"$OUTS")
	fi
	jq -r 'if type == "string" then . elif . == null then "" else . end' <<<"$v"
}

TEAM_TOKEN=$(value concert_team_token)

step "HCP Terraform (Concert's HashiCorp Terraform authentication, and TFC_TOKEN in .env)"
info "concert_team_token:  $TEAM_TOKEN"
info "workspace_url:       $(value workspace_url)"

step "Bootstrap workspace: switch to dynamic AWS credentials"
info "TFC_AWS_PROVIDER_AUTH = true"
info "TFC_AWS_RUN_ROLE_ARN  = $(value bootstrap_aws_run_role_arn)"

step "Concert 'Amazon Web Services' authentication"
info "Access Key Id:      $(value concert_aws_access_key_id)"
info "Secret Access Key:  $(value concert_aws_secret_access_key)"

step "Inputs for 'Fetch Scan files from AWS Inspector' (BUCKET_ARN is the KMS key ARN)"
value inspector_workflow_inputs | jq . 2>/dev/null | sed 's/^/      /' || true

if [[ "${WRITE_ENV:-}" == 1 && -n "$TEAM_TOKEN" ]]; then
	ENV_FILE="$REPO_ROOT/.env"
	[[ -f "$ENV_FILE" ]] || cp "$REPO_ROOT/.env.example" "$ENV_FILE"
	set_env() { # KEY VALUE
		if grep -q "^$1=" "$ENV_FILE"; then
			local tmp
			tmp=$(mktemp) && awk -v k="$1" -v v="$2" 'index($0, k "=") == 1 {print k "=" v; next} {print}' "$ENV_FILE" >"$tmp" && mv "$tmp" "$ENV_FILE"
		else
			echo "$1=$2" >>"$ENV_FILE"
		fi
	}
	set_env TFC_TOKEN "$TEAM_TOKEN"
	set_env TFC_ORG "$TFC_ORG"
	ok "wrote TFC_TOKEN and TFC_ORG to .env"
fi

warn "These are secrets. Don't paste them into chat, tickets or slides."
