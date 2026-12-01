terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # No `cloud` block: this config runs in a VCS-backed HCP Terraform workspace,
  # which supplies the backend itself.
}
