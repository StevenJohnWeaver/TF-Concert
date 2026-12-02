# Lets the bootstrap workspace itself use AWS dynamic provider credentials.
#
# Its first run has to use temporary AWS keys (TFC can't assume a role that
# doesn't exist yet). That run creates this role; then set
#   TFC_AWS_PROVIDER_AUTH = true
#   TFC_AWS_RUN_ROLE_ARN  = <output bootstrap_aws_run_role_arn>
# on the bootstrap workspace and delete the AWS key variables.
# See docs/setup.md, step 3.

data "aws_iam_policy_document" "bootstrap_trust" {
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

    # Only the bootstrap workspace, in whichever project it lives.
    condition {
      test     = "StringLike"
      variable = "${var.tfc_hostname}:sub"
      values   = ["organization:${local.tfc_org}:project:*:workspace:${var.bootstrap_workspace_name}:run_phase:*"]
    }
  }
}

resource "aws_iam_role" "bootstrap" {
  name                 = "${var.bootstrap_workspace_name}-tfc-run"
  assume_role_policy   = data.aws_iam_policy_document.bootstrap_trust.json
  max_session_duration = 3600
}

# The bootstrap manages IAM, KMS, S3, Inspector and EC2 data sources, so it
# needs broad rights. Sandbox account only.
resource "aws_iam_role_policy_attachment" "bootstrap_admin" {
  role       = aws_iam_role.bootstrap.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AdministratorAccess"
}
