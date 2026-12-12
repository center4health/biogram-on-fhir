# -----------------------------------------------------------------------------
# EC2 Instance
# Runs the Biogram sync application on a schedule
# -----------------------------------------------------------------------------

# Get latest Amazon Linux 2023 AMI
data "aws_ami" "amazon_linux_2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-*-x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }

  filter {
    name   = "architecture"
    values = ["x86_64"]
  }
}

# EC2 Instance
resource "aws_instance" "sync" {
  ami                    = data.aws_ami.amazon_linux_2023.id
  instance_type          = var.instance_type
  iam_instance_profile   = aws_iam_instance_profile.ec2.name
  subnet_id              = aws_subnet.private[0].id
  vpc_security_group_ids = [aws_security_group.ec2.id]

  # No public IP - private subnet only
  associate_public_ip_address = false

  # Encrypted root volume
  root_block_device {
    volume_size           = var.ebs_volume_size
    volume_type           = "gp3"
    encrypted             = true
    kms_key_id            = aws_kms_key.main.arn
    delete_on_termination = true

    tags = {
      Name = "${local.name_prefix}-root-volume"
    }
  }

  # IMDSv2 required (no IMDSv1) - security best practice
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "enabled"
  }

  # Enable detailed monitoring
  monitoring = true

  tags = {
    Name = local.instance_name
  }

  # Ensure IAM role is created before the instance
  depends_on = [
    aws_iam_role_policy.s3_access,
    aws_iam_role_policy.dynamodb_access,
    aws_iam_role_policy.secrets_access,
    aws_iam_role_policy.kms_access,
    aws_iam_role_policy.cloudwatch_logs,
    aws_iam_role_policy_attachment.ssm_managed
  ]

  lifecycle {
    # Ignore changes to AMI to prevent instance replacement on AMI updates
    # Use a separate process for AMI updates
    ignore_changes = [ami]
  }
}
