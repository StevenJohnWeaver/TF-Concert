# A deliberately small "app stack": two instances behind a security group in
# the default VPC. Cheap to run, quick to plan, and replaced in about a minute
# when the AMI changes.

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

# One subnet per instance (spread across the default VPC's subnets), looked up
# so each instance can get a fixed private IP inside its subnet's range.
data "aws_subnet" "app" {
  count = var.instance_count
  id    = element(sort(data.aws_subnets.default.ids), count.index)
}

resource "aws_security_group" "app" {
  name_prefix = "${var.app_name}-"
  description = "Concert demo app - egress only"
  vpc_id      = data.aws_vpc.default.id

  egress {
    description = "All outbound"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_instance" "app" {
  count = var.instance_count

  ami           = var.ami_id
  instance_type = var.instance_type
  subnet_id     = data.aws_subnet.app[count.index].id
  # Fixed IP, so a rebuild (Demo 2's AMI change, a reset) keeps the same host
  # identity in Concert Protect instead of adding new hosts. Terraform destroys
  # the old instance before creating its replacement, so the IP is free again.
  private_ip             = cidrhost(data.aws_subnet.app[count.index].cidr_block, var.private_ip_host_number + count.index)
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = var.instance_profile_name # SSM, so Inspector can scan

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    encrypted   = true
    volume_size = 8
  }

  tags = {
    Name = "${var.app_name}-${count.index + 1}"
    role = "app"
  }
}
