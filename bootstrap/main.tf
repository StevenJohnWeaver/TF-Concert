# One-time setup for both demos. Runs in its own HCP Terraform workspace
# (concert-demo-bootstrap, working directory bootstrap/), configured by the
# committed demo.auto.tfvars. Workspace environment variables:
#   - TFE_TOKEN: an organization-owner token (manages workspaces, teams, policy sets)
#   - AWS: temporary keys for the first run, then dynamic credentials via the
#     role in self.tf. See docs/setup.md, step 3.
#
# It creates:
#   - the demo project and VCS-backed workspace (auto-apply OFF)
#   - the instance_type workspace variable Concert edits in Demo 1
#   - AWS dynamic provider credentials (OIDC provider + IAM role) for the workspace
#   - a Terraform policy (tfpolicy) policy set, read from policies/ in this repo,
#     attached to the workspace
#   - a "concert" team with write access to that workspace only, and its token

terraform {
  required_version = ">= 1.6"
  required_providers {
    tfe = {
      source  = "hashicorp/tfe"
      version = ">= 0.83.0" # Terraform policy (tfpolicy) policy sets went GA in 0.83.0
    }
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }
}

locals {
  # Explicit tfc_org wins; otherwise use the org of the workspace running this.
  tfc_org = coalesce(var.tfc_org, try(split("/", var.TFC_WORKSPACE_SLUG)[0], null))
}

# --------------------------------------------------------------------------
# GitHub connection for the VCS-backed app workspace and policy set
# --------------------------------------------------------------------------
# Neither ID set (the default): reuse the GitHub connection of the bootstrap
# workspace itself (GitHub App or OAuth), so it matches whatever you picked
# when you created that workspace. Works with user, team and org tokens.

data "tfe_workspace" "bootstrap" {
  count        = var.vcs_oauth_token_id == null && var.github_app_installation_id == null ? 1 : 0
  name         = var.bootstrap_workspace_name
  organization = local.tfc_org
}

locals {
  explicit_vcs    = var.vcs_oauth_token_id != null || var.github_app_installation_id != null
  inherited_ghain = try(data.tfe_workspace.bootstrap[0].vcs_repo[0].github_app_installation_id, "")
  inherited_oauth = try(data.tfe_workspace.bootstrap[0].vcs_repo[0].oauth_token_id, "")

  github_app_installation_id = local.explicit_vcs ? var.github_app_installation_id : (local.inherited_ghain != "" ? local.inherited_ghain : null)
  vcs_oauth_token_id         = local.explicit_vcs ? var.vcs_oauth_token_id : (local.inherited_ghain == "" && local.inherited_oauth != "" ? local.inherited_oauth : null)
}

check "vcs_connection" {
  assert {
    condition     = local.github_app_installation_id != null || local.vcs_oauth_token_id != null
    error_message = "No GitHub connection found: the bootstrap workspace isn't VCS-connected. Set github_app_installation_id or vcs_oauth_token_id in demo.auto.tfvars."
  }
}

# Authenticates with the TFE_TOKEN environment variable (a sensitive variable
# on the bootstrap workspace). HCP Terraform has no dynamic credentials for
# the tfe provider.
provider "tfe" {
  hostname     = var.tfc_hostname
  organization = local.tfc_org
}

provider "aws" {
  region = var.aws_region
}

# --------------------------------------------------------------------------
# Workspace
# --------------------------------------------------------------------------

resource "tfe_project" "demo" {
  name = var.project_name
}

resource "tfe_workspace" "app" {
  name              = var.workspace_name
  project_id        = tfe_project.demo.id
  description       = "IBM Concert + HCP Terraform demo app stack"
  auto_apply        = false # an approval step in HCP Terraform is part of the story
  queue_all_runs    = false
  working_directory = "terraform"
  terraform_version = "~> 1.17.0" # Terraform policy needs Terraform 1.17 or later
  trigger_patterns  = ["terraform/**/*"]

  # Speculative plans on pull requests (Demo 2) are on by default for VCS
  # workspaces; set explicitly so nobody turns them off by accident.
  speculative_enabled = true

  vcs_repo {
    identifier                 = var.github_repo
    branch                     = var.github_branch
    oauth_token_id             = local.vcs_oauth_token_id
    github_app_installation_id = local.github_app_installation_id
  }

}

# Demo 1 edits this through the API. ami_id is NOT a workspace variable on
# purpose: it lives in terraform.tfvars so Demo 2 can change it through a PR.
resource "tfe_variable" "instance_type" {
  workspace_id = tfe_workspace.app.id
  category     = "terraform"
  key          = "instance_type"
  value        = var.initial_instance_type
  description  = "Changed by IBM Concert in Demo 1"

  lifecycle {
    ignore_changes = [value] # Concert owns the value after bootstrap
  }
}

resource "tfe_variable" "aws_provider_auth" {
  workspace_id = tfe_workspace.app.id
  category     = "env"
  key          = "TFC_AWS_PROVIDER_AUTH"
  value        = "true"
}

resource "tfe_variable" "aws_run_role_arn" {
  workspace_id = tfe_workspace.app.id
  category     = "env"
  key          = "TFC_AWS_RUN_ROLE_ARN"
  value        = aws_iam_role.tfc_run.arn
}

resource "tfe_variable" "aws_region" {
  workspace_id = tfe_workspace.app.id
  category     = "terraform"
  key          = "aws_region"
  value        = var.aws_region
}

# --------------------------------------------------------------------------
# AWS dynamic provider credentials (no static keys in the workspace)
# --------------------------------------------------------------------------

data "tls_certificate" "tfc" {
  url = "https://${var.tfc_hostname}"
}

resource "aws_iam_openid_connect_provider" "tfc" {
  count = var.create_oidc_provider ? 1 : 0

  url             = data.tls_certificate.tfc.url
  client_id_list  = ["aws.workload.identity"]
  thumbprint_list = [data.tls_certificate.tfc.certificates[0].sha1_fingerprint]
}

data "aws_iam_openid_connect_provider" "existing" {
  count = var.create_oidc_provider ? 0 : 1
  url   = "https://${var.tfc_hostname}"
}

locals {
  oidc_provider_arn = var.create_oidc_provider ? aws_iam_openid_connect_provider.tfc[0].arn : data.aws_iam_openid_connect_provider.existing[0].arn
}

data "aws_iam_policy_document" "tfc_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.tfc_hostname}:aud"
      values   = ["aws.workload.identity"]
    }

    # Only plan/apply runs of this one workspace can assume the role.
    condition {
      test     = "StringLike"
      variable = "${var.tfc_hostname}:sub"
      values   = ["organization:${local.tfc_org}:project:${var.project_name}:workspace:${var.workspace_name}:run_phase:*"]
    }
  }
}

resource "aws_iam_role" "tfc_run" {
  name               = "${var.workspace_name}-tfc-run"
  assume_role_policy = data.aws_iam_policy_document.tfc_trust.json
}

# Sandbox account only. Scope this down for anything that is not a throwaway account.
resource "aws_iam_role_policy_attachment" "tfc_run_ec2" {
  role       = aws_iam_role.tfc_run.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2FullAccess"
}

# --------------------------------------------------------------------------
# Policy set: Terraform policy (tfpolicy), read from policies/ in this repo
# --------------------------------------------------------------------------

resource "tfe_policy_set" "demo" {
  name          = "concert-demo-guardrails"
  description   = "Guardrails every change to the demo app must pass, whoever requests it"
  kind          = "tfpolicy"
  policies_path = "policies"
  workspace_ids = [tfe_workspace.app.id]

  # Terraform policy sets are VCS-backed. Enforcement levels live in the
  # .policy.hcl files (both policies are "mandatory").
  vcs_repo {
    identifier                 = var.github_repo
    branch                     = var.github_branch
    oauth_token_id             = local.vcs_oauth_token_id
    github_app_installation_id = local.github_app_installation_id
  }
}

# Sets `input "approved_amis"` in policies/approved-amis.policy.hcl.
resource "tfe_policy_set_parameter" "approved_amis" {
  policy_set_id = tfe_policy_set.demo.id
  key           = "approved_amis"
  value         = jsonencode(var.approved_amis)
}

# --------------------------------------------------------------------------
# Concert's identity in HCP Terraform: a team that can only touch this workspace
# --------------------------------------------------------------------------

resource "tfe_team" "concert" {
  name       = "ibm-concert"
  visibility = "organization"
}

resource "tfe_team_access" "concert" {
  team_id      = tfe_team.concert.id
  workspace_id = tfe_workspace.app.id
  access       = "write" # read workspace, edit variables, queue and apply runs
}

resource "tfe_team_token" "concert" {
  team_id = tfe_team.concert.id
}
