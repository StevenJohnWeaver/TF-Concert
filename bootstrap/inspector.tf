# Amazon Inspector setup for Demo 2, so the Concert Protect finding is real:
# Inspector scans the demo instances (running the older, vulnerable AMI) for
# CVEs, and IBM's "Fetch Scan files from AWS Inspector" Concert workflow pulls
# the findings into Concert.
#
#   1. Instance profile with SSM permissions: Inspector's default (agent-based)
#      EC2 scanning works through Systems Manager.
#   2. Inspector EC2 scanning switched on for this account.
#   3. An S3 bucket + KMS key that Inspector exports findings reports to
#      (Inspector requires a customer managed KMS key for report export).
#   4. A least-privilege IAM user whose access key goes into Concert's
#      "Amazon Web Services" authentication.
#
# Sandbox account only. Turn the whole file off with enable_inspector = false.

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  account_id  = data.aws_caller_identity.current.account_id
  partition   = data.aws_partition.current.partition
  inspector   = var.enable_inspector ? 1 : 0
  report_arns = "arn:${local.partition}:inspector2:${var.aws_region}:${local.account_id}:report/*"
}

# --------------------------------------------------------------------------
# 1. Instance profile (SSM) for the app instances
# --------------------------------------------------------------------------

data "aws_iam_policy_document" "ec2_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "app_instance" {
  count              = local.inspector
  name               = "${var.workspace_name}-instance"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

resource "aws_iam_role_policy_attachment" "app_instance_ssm" {
  count      = local.inspector
  role       = aws_iam_role.app_instance[0].name
  policy_arn = "arn:${local.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "app" {
  count = local.inspector
  name  = "${var.workspace_name}-instance"
  role  = aws_iam_role.app_instance[0].name
}

# The workspace's run role must be allowed to hand this role to EC2.
data "aws_iam_policy_document" "tfc_run_pass_role" {
  count = local.inspector
  statement {
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.app_instance[0].arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "tfc_run_pass_role" {
  count  = local.inspector
  name   = "pass-app-instance-role"
  role   = aws_iam_role.tfc_run.id
  policy = data.aws_iam_policy_document.tfc_run_pass_role[0].json
}

resource "tfe_variable" "instance_profile_name" {
  count        = local.inspector
  workspace_id = tfe_workspace.app.id
  category     = "terraform"
  key          = "instance_profile_name"
  value        = aws_iam_instance_profile.app[0].name
  description  = "SSM instance profile so Amazon Inspector can scan the instances"
}

# --------------------------------------------------------------------------
# 2. Inspector EC2 scanning
# --------------------------------------------------------------------------

# Destroying this resource turns Inspector EC2 scanning off again. If your
# account is managed by an Inspector delegated administrator, enable scanning
# there instead and set manage_inspector_enablement = false.
resource "aws_inspector2_enabler" "ec2" {
  count          = var.enable_inspector && var.manage_inspector_enablement ? 1 : 0
  account_ids    = [local.account_id]
  resource_types = ["EC2"]
}

# --------------------------------------------------------------------------
# 3. Findings report destination: KMS key + S3 bucket
# --------------------------------------------------------------------------

data "aws_iam_policy_document" "report_key" {
  count = local.inspector

  statement {
    sid       = "AccountAdmin"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:${local.partition}:iam::${local.account_id}:root"]
    }
  }

  statement {
    sid       = "AllowInspectorReports"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["inspector2.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = [local.report_arns]
    }
  }
}

resource "aws_kms_key" "inspector_reports" {
  count                   = local.inspector
  description             = "Concert demo: Amazon Inspector findings reports"
  deletion_window_in_days = 7
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.report_key[0].json
}

resource "aws_kms_alias" "inspector_reports" {
  count         = local.inspector
  name          = "alias/${var.workspace_name}-inspector-reports"
  target_key_id = aws_kms_key.inspector_reports[0].key_id
}

resource "aws_s3_bucket" "inspector_reports" {
  count         = local.inspector
  bucket_prefix = "${var.workspace_name}-inspector-"
  force_destroy = true # sandbox: reports are disposable
}

resource "aws_s3_bucket_ownership_controls" "inspector_reports" {
  count  = local.inspector
  bucket = aws_s3_bucket.inspector_reports[0].id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "inspector_reports" {
  count                   = local.inspector
  bucket                  = aws_s3_bucket.inspector_reports[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "inspector_reports" {
  count  = local.inspector
  bucket = aws_s3_bucket.inspector_reports[0].id
  rule {
    id     = "expire-reports"
    status = "Enabled"
    filter {}
    expiration {
      days = 30
    }
  }
}

data "aws_iam_policy_document" "report_bucket" {
  count = local.inspector
  statement {
    sid = "AllowInspectorReports"
    actions = [
      "s3:PutObject",
      "s3:PutObjectAcl",
      "s3:AbortMultipartUpload",
    ]
    resources = ["${aws_s3_bucket.inspector_reports[0].arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["inspector2.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = [local.report_arns]
    }
  }
}

resource "aws_s3_bucket_policy" "inspector_reports" {
  count      = local.inspector
  bucket     = aws_s3_bucket.inspector_reports[0].id
  policy     = data.aws_iam_policy_document.report_bucket[0].json
  depends_on = [aws_s3_bucket_public_access_block.inspector_reports]
}

# --------------------------------------------------------------------------
# 4. Concert's AWS identity (access key for the "Amazon Web Services" auth)
# --------------------------------------------------------------------------

resource "aws_iam_user" "concert" {
  count = local.inspector
  name  = "${var.workspace_name}-concert"
}

data "aws_iam_policy_document" "concert" {
  count = local.inspector

  statement {
    sid = "InspectorReports"
    actions = [
      "inspector2:CreateFindingsReport",
      "inspector2:GetFindingsReportStatus",
      "inspector2:ListFindings",
    ]
    resources = ["*"]
  }

  statement {
    sid = "ReadReports"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:ListBucket",
      "s3:GetBucketLocation",
    ]
    resources = [
      aws_s3_bucket.inspector_reports[0].arn,
      "${aws_s3_bucket.inspector_reports[0].arn}/*",
    ]
  }

  statement {
    sid       = "UseReportKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [aws_kms_key.inspector_reports[0].arn]
  }
}

resource "aws_iam_user_policy" "concert" {
  count  = local.inspector
  name   = "concert-inspector-reports"
  user   = aws_iam_user.concert[0].name
  policy = data.aws_iam_policy_document.concert[0].json
}

# The secret ends up in this bootstrap's local state file. Fine for a sandbox;
# keep the state file private and delete the key when the demo is retired.
resource "aws_iam_access_key" "concert" {
  count = local.inspector
  user  = aws_iam_user.concert[0].name
}
