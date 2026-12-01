# Every case runs against the whole policy set (tfpolicy test --policies=policies),
# the same way HCP Terraform evaluates it.

# Demo 2 fix: replacement onto the patched image (evaluated as a create)
resource "aws_instance" "replace_with_patched_ami" {
  meta = {
    operation = "create"
  }
  attrs = {
    ami           = "ami-patched"
    instance_type = "t3.micro"
  }
  inputs {
    approved_amis = ["ami-patched"]
  }
}

# Demo 2 failure beat: typo'd or unapproved image
resource "aws_instance" "replace_with_unapproved_ami" {
  expect_failure = true
  meta = {
    operation = "create"
  }
  attrs = {
    ami           = "ami-typo"
    instance_type = "t3.micro"
  }
  inputs {
    approved_amis = ["ami-patched"]
  }
}

# Demo 1 must not trip this policy: in-place update of an instance that is
# still on the vulnerable (unapproved) image.
resource "aws_instance" "demo1_update_on_vulnerable_ami" {
  meta = {
    operation = "update"
  }
  prior_attrs = {
    ami           = "ami-vulnerable"
    instance_type = "t3.micro"
  }
  attrs = {
    ami           = "ami-vulnerable"
    instance_type = "t3.small"
  }
  inputs {
    approved_amis = ["ami-patched"]
  }
}
