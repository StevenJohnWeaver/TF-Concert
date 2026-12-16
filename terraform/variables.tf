variable "aws_region" {
  type        = string
  default     = "us-east-1"
  description = "Region of the sandbox account."
}

variable "app_name" {
  type        = string
  default     = "concert-demo-app"
  description = "Prefix for resource names."
}

variable "instance_count" {
  type        = number
  default     = 2
  description = "Number of app instances. Two gives Concert Protect more than one affected asset in Demo 2."
}

variable "private_ip_host_number" {
  type        = number
  default     = 200
  description = "Host number of each instance's fixed private IP within its subnet (cidrhost). High enough to stay clear of AWS's reserved addresses and most other instances."
}

# Demo 1 changes this. It is a WORKSPACE variable in HCP Terraform (created by
# ../bootstrap), so Concert edits it through the API. Deliberately no
# validation block: the point of the demo is that HCP Terraform policy, not the
# config author, decides what is allowed.
variable "instance_type" {
  type        = string
  default     = "t3.micro"
  description = "EC2 instance type. Set by the instance_type workspace variable."
}

# Set by ../bootstrap as a workspace variable. Gives the instances the SSM
# permissions Amazon Inspector needs to scan them for CVEs (Demo 2's finding).
# Null locally, so a plain `terraform plan` doesn't need it.
variable "instance_profile_name" {
  type        = string
  default     = null
  description = "IAM instance profile with AmazonSSMManagedInstanceCore, for Inspector scanning."
}

# Demo 2 changes this. It lives in terraform.tfvars in Git, so the fix goes
# through a pull request. Do NOT also create an ami_id workspace variable:
# workspace variables override terraform.tfvars and the PR would have no effect.
variable "ami_id" {
  type        = string
  description = "AMI for the app instances. Set in terraform.tfvars."
}
