# Demo 2 policy: every instance a run creates must use an approved AMI.
#
# Changing an instance's AMI forces replacement, which Terraform policy
# evaluates as a delete plus a create, so `operations = ["create"]` checks
# exactly the instances that are new or whose image is changing. An in-place
# update (Demo 1's instance_type change) is not a create, so instances still
# on the vulnerable image don't block Demo 1.

# Set by the approved_amis policy set parameter (see ../bootstrap). The empty
# default fails closed: until the parameter is set, no new instance passes.
input "approved_amis" {
  type        = list(string)
  description = "AMIs that new instances may use. The patched image is on it; the vulnerable one is not."
  default     = []
}

resource_policy "aws_instance" "approved_amis" {
  operations        = ["create"]
  enforcement_level = "mandatory"

  enforce {
    condition     = core::contains(input.approved_amis, attrs.ami)
    error_message = "AMI ${attrs.ami} is not on the approved image list."
  }
}
