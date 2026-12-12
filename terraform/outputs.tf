# -----------------------------------------------------------------------------
# VPC Outputs
# -----------------------------------------------------------------------------

output "vpc_id" {
  description = "ID of the VPC"
  value       = aws_vpc.main.id
}

output "private_subnet_ids" {
  description = "IDs of private subnets"
  value       = aws_subnet.private[*].id
}

output "public_subnet_ids" {
  description = "IDs of public subnets"
  value       = aws_subnet.public[*].id
}

output "firewall_subnet_ids" {
  description = "IDs of firewall subnets"
  value       = aws_subnet.firewall[*].id
}

# -----------------------------------------------------------------------------
# Network Firewall Outputs
# -----------------------------------------------------------------------------

output "network_firewall_arn" {
  description = "ARN of the Network Firewall"
  value       = aws_networkfirewall_firewall.main.arn
}

output "network_firewall_log_group" {
  description = "CloudWatch log group for Network Firewall alerts"
  value       = aws_cloudwatch_log_group.firewall.name
}

# -----------------------------------------------------------------------------
# Storage Outputs
# -----------------------------------------------------------------------------

output "data_bucket_name" {
  description = "Name of the S3 bucket for FHIR data"
  value       = aws_s3_bucket.data.id
}

output "data_bucket_arn" {
  description = "ARN of the S3 bucket for FHIR data"
  value       = aws_s3_bucket.data.arn
}

output "dynamodb_table_name" {
  description = "Name of the DynamoDB table"
  value       = aws_dynamodb_table.fhir.name
}

output "dynamodb_table_arn" {
  description = "ARN of the DynamoDB table"
  value       = aws_dynamodb_table.fhir.arn
}

# -----------------------------------------------------------------------------
# SQS Outputs
# -----------------------------------------------------------------------------

output "sqs_queue_url" {
  description = "URL of the biogram SQS queue"
  value       = aws_sqs_queue.biogram.url
}

output "sqs_queue_arn" {
  description = "ARN of the biogram SQS queue"
  value       = aws_sqs_queue.biogram.arn
}

output "sqs_dlq_url" {
  description = "URL of the biogram dead-letter queue"
  value       = aws_sqs_queue.biogram_dlq.url
}

# -----------------------------------------------------------------------------
# Secrets Outputs
# -----------------------------------------------------------------------------

output "secret_arn" {
  description = "ARN of the Secrets Manager secret (populate with FHIR credentials)"
  value       = aws_secretsmanager_secret.fhir_credentials.arn
}

output "secret_name" {
  description = "Name of the Secrets Manager secret"
  value       = aws_secretsmanager_secret.fhir_credentials.name
}

# -----------------------------------------------------------------------------
# Compute Outputs
# -----------------------------------------------------------------------------

output "ec2_instance_id" {
  description = "ID of the EC2 instance"
  value       = aws_instance.sync.id
}

output "ec2_instance_private_ip" {
  description = "Private IP of the EC2 instance"
  value       = aws_instance.sync.private_ip
}

# -----------------------------------------------------------------------------
# Access Information
# -----------------------------------------------------------------------------

output "ssm_connect_command" {
  description = "Command to connect to EC2 via SSM Session Manager"
  value       = "aws ssm start-session --target ${aws_instance.sync.id}"
}

# -----------------------------------------------------------------------------
# KMS Outputs
# -----------------------------------------------------------------------------

output "kms_key_arn" {
  description = "ARN of the KMS key used for encryption"
  value       = aws_kms_key.main.arn
}

output "kms_key_alias" {
  description = "Alias of the KMS key"
  value       = aws_kms_alias.main.name
}

# -----------------------------------------------------------------------------
# Logging Outputs
# -----------------------------------------------------------------------------

output "cloudwatch_log_group_app" {
  description = "CloudWatch log group for application logs"
  value       = aws_cloudwatch_log_group.app.name
}

output "cloudtrail_name" {
  description = "Name of the CloudTrail trail"
  value       = aws_cloudtrail.main.name
}

# -----------------------------------------------------------------------------
# AWS Config Outputs
# -----------------------------------------------------------------------------

output "config_recorder_id" {
  description = "ID of the AWS Config recorder"
  value       = var.enable_config ? aws_config_configuration_recorder.main[0].id : null
}

output "config_conformance_pack_arn" {
  description = "ARN of the HIPAA conformance pack"
  value       = var.enable_config ? aws_config_conformance_pack.hipaa[0].arn : null
}

# -----------------------------------------------------------------------------
# Security Hub Outputs
# -----------------------------------------------------------------------------

output "securityhub_enabled" {
  description = "Whether Security Hub is enabled"
  value       = var.enable_securityhub
}

# -----------------------------------------------------------------------------
# GuardDuty Outputs
# -----------------------------------------------------------------------------

output "guardduty_detector_id" {
  description = "ID of the GuardDuty detector"
  value       = var.enable_guardduty ? aws_guardduty_detector.main[0].id : null
}

# -----------------------------------------------------------------------------
# Backup Outputs
# -----------------------------------------------------------------------------

output "backup_vault_arn" {
  description = "ARN of the AWS Backup vault"
  value       = var.enable_backup ? aws_backup_vault.main[0].arn : null
}
