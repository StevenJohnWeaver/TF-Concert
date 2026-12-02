output "workspace_id" {
  value = tfe_workspace.app.id
}

output "workspace_url" {
  value = "https://${var.tfc_hostname}/app/${local.tfc_org}/workspaces/${var.workspace_name}"
}

output "aws_run_role_arn" {
  value = aws_iam_role.tfc_run.arn
}

output "concert_team_token" {
  description = "The Concert team token, for Concert's HashiCorp Terraform authentication and TFC_TOKEN in .env. Read it with scripts/bootstrap-outputs.sh."
  value       = tfe_team_token.concert.token
  sensitive   = true
}

# --- Inputs for Concert's "Fetch Scan files from AWS Inspector" workflow ---

output "inspector_workflow_inputs" {
  description = "Values for the Fetch Scan files from AWS Inspector workflow. NOTE: its BUCKET_ARN input is passed to Inspector as the KMS key ARN."
  value = var.enable_inspector ? {
    BUCKET_NAME             = aws_s3_bucket.inspector_reports[0].bucket
    BUCKET_ARN              = aws_kms_key.inspector_reports[0].arn # yes, the KMS key ARN
    aws_region              = var.aws_region
    keyPrefix               = "reports"
    REPORT_FORMAT           = "JSON"
    is_s3_regional_endpoint = true
  } : null
}

output "concert_aws_access_key_id" {
  description = "Access Key Id for Concert's Amazon Web Services authentication."
  value       = var.enable_inspector ? aws_iam_access_key.concert[0].id : null
}

output "concert_aws_secret_access_key" {
  description = "Secret Access Key for Concert's Amazon Web Services authentication. Read it with scripts/bootstrap-outputs.sh."
  value       = var.enable_inspector ? aws_iam_access_key.concert[0].secret : null
  sensitive   = true
}

output "bootstrap_aws_run_role_arn" {
  description = "Set as TFC_AWS_RUN_ROLE_ARN on the bootstrap workspace after its first run (with TFC_AWS_PROVIDER_AUTH = true), then delete the temporary AWS keys."
  value       = aws_iam_role.bootstrap.arn
}
