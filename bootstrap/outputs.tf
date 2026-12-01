output "workspace_id" {
  value = tfe_workspace.app.id
}

output "workspace_url" {
  value = "https://${var.tfc_hostname}/app/${var.tfc_org}/workspaces/${var.workspace_name}"
}

output "aws_run_role_arn" {
  value = aws_iam_role.tfc_run.arn
}

output "concert_team_token" {
  description = "Store this as a Concert credential (and in TFC_TOKEN for the scripts). `terraform output -raw concert_team_token`"
  value       = tfe_team_token.concert.token
  sensitive   = true
}
