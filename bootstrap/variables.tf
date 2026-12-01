variable "tfc_hostname" {
  type    = string
  default = "app.terraform.io"
}

variable "tfc_org" {
  type        = string
  description = "HCP Terraform organization (Standard tier or above, for policies and teams)."
}

variable "project_name" {
  type    = string
  default = "concert-demo"
}

variable "workspace_name" {
  type    = string
  default = "concert-demo-app"
}

variable "github_repo" {
  type        = string
  description = "owner/name of the repo that holds this kit, e.g. acme/concert-hcp-terraform-demo."
}

variable "github_branch" {
  type        = string
  default     = "main"
  description = "Branch the workspace tracks. Demo 2 PRs target this branch."
}

variable "vcs_oauth_token_id" {
  type        = string
  default     = null
  description = "OAuth token ID of the org's GitHub VCS provider (ot-...). Set this OR github_app_installation_id."
}

variable "github_app_installation_id" {
  type        = string
  default     = null
  description = "HCP Terraform GitHub App installation ID (ghain-...). Set this OR vcs_oauth_token_id."
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "create_oidc_provider" {
  type        = bool
  default     = true
  description = "Set false if the account already has an OIDC provider for app.terraform.io."
}

variable "initial_instance_type" {
  type    = string
  default = "t3.micro"
}

variable "approved_amis" {
  type        = list(string)
  description = "AMIs new instances may use (policy set parameter for the approved-amis policy). Include the PATCHED AMI; leave the vulnerable one out."
}

variable "enable_inspector" {
  type        = bool
  default     = true
  description = "Set up Amazon Inspector so Demo 2 starts from a real CVE finding (see inspector.tf)."
}

variable "manage_inspector_enablement" {
  type        = bool
  default     = true
  description = "Turn Inspector EC2 scanning on from here. Set false if a delegated administrator manages Inspector for the account, or it is already on."
}
