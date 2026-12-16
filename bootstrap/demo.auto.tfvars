# Settings for the bootstrap. Committed on purpose: nothing here is secret, and
# a commit that changes this file triggers a run in the bootstrap workspace.
# Secrets (TFE_TOKEN, temporary AWS keys) are workspace variables instead.
# The HCP Terraform organization is read from the bootstrap workspace itself.

github_repo   = "StevenJohnWeaver/TF-Concert"
github_branch = "main"

# GitHub connection for the app workspace and policy set the bootstrap creates.
# Leave both unset: the bootstrap reuses the connection of its own workspace
# (concert-demo-bootstrap). Set one only to use a different connection:
# github_app_installation_id = "ghain-..."
# vcs_oauth_token_id         = "ot-..."

aws_region = "us-east-1" # the AMIs below only exist in us-east-1

# This AWS account already has an IAM OIDC provider for app.terraform.io, so
# reuse it instead of creating a second one.
create_oidc_provider = false

# Only the patched image is approved for new instances. The stack still runs
# on the vulnerable image (ami-0152204c1a187337c, 2023.12.20260608.0) until
# Demo 2 replaces it. To rebuild on the vulnerable image (full reset, see
# docs/runbook.md), add it back here temporarily.
approved_amis = [
  "ami-0e44ec6b0201b9709", # patched: al2023-ami-2023.12.20261215.0-kernel-6.1 (Demo 2's target)
  "ami-02771ddfb8e749b97", # previous patched image: 2023.12.20261127.0
  "ami-0152204c1a187337c", # TEMPORARY (full reset): vulnerable June image; remove after the rebuild
]

# Amazon Inspector for Demo 2's finding (inspector.tf). Set
# manage_inspector_enablement = false if Inspector is already on in the
# account or managed by a delegated administrator.
enable_inspector            = true
manage_inspector_enablement = true

# Must match the name you give the bootstrap workspace in HCP Terraform.
bootstrap_workspace_name = "concert-demo-bootstrap"
