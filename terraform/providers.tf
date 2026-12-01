# HCP Terraform sets TFC_WORKSPACE_SLUG ("<org>/<workspace>") on every run and
# passes it in as a Terraform variable when one with that name is declared.
# The defaults only apply to local `terraform plan` runs.
variable "TFC_WORKSPACE_SLUG" {
  type        = string
  default     = "local/local"
  description = "Set automatically by HCP Terraform. Do not set by hand."
}

locals {
  tfc_org       = split("/", var.TFC_WORKSPACE_SLUG)[0]
  tfc_workspace = split("/", var.TFC_WORKSPACE_SLUG)[1]
}

# Credentials come from HCP Terraform dynamic provider credentials
# (TFC_AWS_PROVIDER_AUTH / TFC_AWS_RUN_ROLE_ARN on the workspace), so there are
# no static keys anywhere.
provider "aws" {
  region = var.aws_region

  # Every resource carries the workspace that owns it. This is how a Concert
  # finding on an EC2 instance is traced back to the HCP Terraform workspace
  # (Demo 2, step 2).
  default_tags {
    tags = {
      tfc_org       = local.tfc_org
      tfc_workspace = local.tfc_workspace
      managed_by    = "hcp-terraform"
      demo          = "concert-hcp-terraform"
    }
  }
}
