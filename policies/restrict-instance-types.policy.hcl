# Demo 1 policy: EC2 instances that a run creates or changes must use an
# approved instance type. m5.2xlarge is not on the list, so Concert's first
# request is blocked.

input "allowed_instance_types" {
  type        = list(string)
  description = "EC2 instance types the demo app may use."
  default     = ["t3.micro", "t3.small", "t3.medium"]
}

resource_policy "aws_instance" "allowed_instance_types" {
  # Only resources this run touches. Existing instances are left alone.
  operations        = ["create", "update"]
  enforcement_level = "mandatory"

  enforce {
    condition     = core::contains(input.allowed_instance_types, attrs.instance_type)
    error_message = "Instance type ${attrs.instance_type} is not allowed. Allowed types: ${core::join(", ", input.allowed_instance_types)}."
  }
}
