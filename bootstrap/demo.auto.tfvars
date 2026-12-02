# Settings for the bootstrap. Committed on purpose: nothing here is secret, and
# a commit that changes this file triggers a run in the bootstrap workspace.
# Secrets (TFE_TOKEN, temporary AWS keys) are workspace variables instead.
# The HCP Terraform organization is read from the bootstrap workspace itself.

github_repo   = "StevenJohnWeaver/TF-Concert"
github_branch = "main"

# The GitHub connection HCP Terraform uses for VCS. Set exactly ONE of these
# (Organization settings > Version Control > Providers for ot-..., or the
# GitHub App installation shown when you connect a workspace for ghain-...).
vcs_oauth_token_id = "ot-REPLACE_ME"
# github_app_installation_id = "ghain-REPLACE_ME"

aws_region = "us-east-1" # the AMIs below only exist in us-east-1

# FIRST DEPLOY: both images, so the stack can be built on the vulnerable one.
# AFTER THE FIRST DEPLOY: remove the vulnerable AMI (the second line) and
# commit. From then on, only the patched image is approved for new instances.
approved_amis = [
  "ami-02771ddfb8e749b97", # patched:    al2023-ami-2023.12.20261127.0-kernel-6.1
  "ami-0152204c1a187337c", # vulnerable: al2023-ami-2023.12.20260608.0-kernel-6.1  <- remove after first deploy
]

# Amazon Inspector for Demo 2's finding (inspector.tf). Set
# manage_inspector_enablement = false if Inspector is already on in the
# account or managed by a delegated administrator.
enable_inspector            = true
manage_inspector_enablement = true

# Must match the name you give the bootstrap workspace in HCP Terraform.
bootstrap_workspace_name = "concert-demo-bootstrap"
