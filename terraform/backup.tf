# -----------------------------------------------------------------------------
# AWS Backup for EBS Volumes
# Daily backups with 35-day retention for HIPAA compliance
# -----------------------------------------------------------------------------

# Backup vault with KMS encryption
resource "aws_backup_vault" "main" {
  count       = var.enable_backup ? 1 : 0
  name        = "${local.name_prefix}-vault"
  kms_key_arn = aws_kms_key.main.arn

  tags = {
    Name = "${local.name_prefix}-vault"
  }
}

# Backup plan — daily at 5:00 AM UTC, 35-day retention
resource "aws_backup_plan" "main" {
  count = var.enable_backup ? 1 : 0
  name  = "${local.name_prefix}-daily"

  rule {
    rule_name         = "daily-backup"
    target_vault_name = aws_backup_vault.main[0].name
    schedule          = "cron(0 5 * * ? *)"

    lifecycle {
      delete_after = 35
    }
  }

  tags = {
    Name = "${local.name_prefix}-daily"
  }
}

# IAM role for AWS Backup
resource "aws_iam_role" "backup" {
  count = var.enable_backup ? 1 : 0
  name  = "${local.name_prefix}-backup-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "backup.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })

  tags = {
    Name = "${local.name_prefix}-backup-role"
  }
}

resource "aws_iam_role_policy_attachment" "backup" {
  count      = var.enable_backup ? 1 : 0
  role       = aws_iam_role.backup[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_iam_role_policy_attachment" "backup_restores" {
  count      = var.enable_backup ? 1 : 0
  role       = aws_iam_role.backup[0].name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
}

# Select EC2 instance by tag for backup
resource "aws_backup_selection" "ec2" {
  count        = var.enable_backup ? 1 : 0
  name         = "${local.name_prefix}-ec2"
  iam_role_arn = aws_iam_role.backup[0].arn
  plan_id      = aws_backup_plan.main[0].id

  selection_tag {
    type  = "STRINGEQUALS"
    key   = "Name"
    value = local.instance_name
  }
}
