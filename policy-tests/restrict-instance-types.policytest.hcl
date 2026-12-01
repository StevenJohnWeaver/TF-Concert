# Every case runs against the whole policy set (tfpolicy test --policies=policies),
# the same way HCP Terraform evaluates it.

# Demo 1, second pass: in-place change to an allowed type
resource "aws_instance" "update_to_t3_small" {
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
}

# Demo 1, first pass: blocked
resource "aws_instance" "update_to_m5_2xlarge" {
  expect_failure = true
  meta = {
    operation = "update"
  }
  prior_attrs = {
    ami           = "ami-vulnerable"
    instance_type = "t3.micro"
  }
  attrs = {
    ami           = "ami-vulnerable"
    instance_type = "m5.2xlarge"
  }
}

resource "aws_instance" "create_disallowed_type" {
  expect_failure = true
  meta = {
    operation = "create"
  }
  attrs = {
    ami           = "ami-patched"
    instance_type = "c5.4xlarge"
  }
  inputs {
    approved_amis = ["ami-patched"] # so only the instance type can fail
  }
}
