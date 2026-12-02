variable "tfc_hostname" {
  type    = string
  default = "app.terraform.io"
}

variable "tfc_org" {
  type        = string
  default     = null
  description = "HCP Terraform organization (Standard tier or above, for policies and teams). Leave unset when this runs in HCP Terraform: it is read from the bootstrap workspace."
}

# Set automatically by HCP Terraform on every run ("<org>/<workspace>").
variable "TFC_WORKSPACE_SLUG" {
  type        = string
  default     = null
  description = "Set automatically by HCP Terraform. Do not set by hand."
}

variable "bootstrap_workspace_name" {
  type        = string
  default     = "concert-demo-bootstrap"
  description = "Name of the HCP Terraform workspace that runs this bootstrap. It gets its own AWS dynamic-credentials role (self.tf)."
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
  description = "OAuth token ID of an OAuth-based GitHub VCS provider (ot-...). Leave unset to reuse the bootstrap workspace's connection."
}

variable "github_app_installation_id" {
  type        = string
  default     = null
  description = "HCP Terraform GitHub App installation ID (ghain-...). Leave unset to reuse the bootstrap workspace's connection."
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
