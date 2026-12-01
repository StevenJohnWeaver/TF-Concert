# One-time setup for both demos. Run locally (or in its own HCP Terraform
# workspace) with:
#   - TFE_TOKEN: a user or org token that can manage workspaces, teams and policies
#   - AWS credentials for the sandbox account (admin, just for this bootstrap)
#
# It creates:
#   - the demo project and VCS-backed workspace (auto-apply OFF)
#   - the instance_type workspace variable Concert edits in Demo 1
#   - AWS dynamic provider credentials (OIDC provider + IAM role) for the workspace
#   - a hard-mandatory policy set (Sentinel or OPA) attached to the workspace
#   - a "concert" team with write access to that workspace only, and its token

terraform {
  required_version = ">= 1.6"
  required_providers {
    tfe = {
      source  = "hashicorp/tfe"
      version = "~> 0.60"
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

provider "tfe" {
  hostname     = var.tfc_hostname
  organization = var.tfc_org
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
  trigger_patterns  = ["terraform/**/*"]

  # Speculative plans on pull requests (Demo 2) are on by default for VCS
  # workspaces; set explicitly so nobody turns them off by accident.
  speculative_enabled = true

  vcs_repo {
    identifier                 = var.github_repo
    branch                     = var.github_branch
    oauth_token_id             = var.vcs_oauth_token_id
    github_app_installation_id = var.github_app_installation_id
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
      values   = ["organization:${var.tfc_org}:project:${var.project_name}:workspace:${var.workspace_name}:run_phase:*"]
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
# Policy set (hard-mandatory, so a bad change visibly fails)
# --------------------------------------------------------------------------

locals {
  sentinel_dir = "${path.module}/../policies/sentinel"
  opa_dir      = "${path.module}/../policies/opa"
  use_opa      = var.policy_engine == "opa"
}

resource "tfe_policy" "instance_types" {
  name         = "restrict-instance-types"
  description  = "Only t3.micro / t3.small / t3.medium (Demo 1)"
  kind         = var.policy_engine
  enforce_mode = "hard-mandatory"
  policy       = local.use_opa ? file("${local.opa_dir}/restrict_instance_types.rego") : file("${local.sentinel_dir}/restrict-instance-types.sentinel")
  query        = local.use_opa ? "data.terraform.policies.instance_types.deny" : null
}

resource "tfe_policy" "approved_amis" {
  name         = "approved-amis"
  description  = "New or changed instances must use an approved AMI (Demo 2)"
  kind         = var.policy_engine
  enforce_mode = "hard-mandatory"
  policy = local.use_opa ? templatefile("${local.opa_dir}/approved_amis.rego.tftpl", {
    approved_amis_json = jsonencode(var.approved_amis)
  }) : file("${local.sentinel_dir}/approved-amis.sentinel")
  query = local.use_opa ? "data.terraform.policies.approved_amis.deny" : null
}

resource "tfe_policy_set" "demo" {
  name          = "concert-demo-guardrails"
  description   = "Guardrails every change to the demo app must pass, whoever requests it"
  kind          = var.policy_engine
  agent_enabled = true
  policy_ids    = [tfe_policy.instance_types.id, tfe_policy.approved_amis.id]
  workspace_ids = [tfe_workspace.app.id]
}

resource "tfe_policy_set_parameter" "approved_amis" {
  count         = local.use_opa ? 0 : 1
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
