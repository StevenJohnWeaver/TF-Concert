output "instance_ids" {
  value = aws_instance.app[*].id
}

output "private_ips" {
  description = "Fixed: Concert Protect identifies the hosts by these."
  value       = aws_instance.app[*].private_ip
}

output "instance_type" {
  value = var.instance_type
}

output "ami_id" {
  value = var.ami_id
}

output "owning_workspace" {
  description = "What Concert reads from the tfc_workspace tag."
  value       = "${local.tfc_org}/${local.tfc_workspace}"
}
