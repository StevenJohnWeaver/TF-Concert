# Shared settings for every policy in this policy set. The policy block is
# directory-wide (like Terraform's terraform block), so it lives in one file.
# required_providers lets `tfpolicy validate` / `tfpolicy test` check attribute
# names against the AWS provider schema.

policy {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0.0, < 6.0.0"
    }
  }

  terraform_config {
    required_version = ">= 1.17.0"
  }
}
