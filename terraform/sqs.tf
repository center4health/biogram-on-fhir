# -----------------------------------------------------------------------------
# SQS Queue for Patient S3 Path Notifications
# Receives S3 paths of new/modified patients after FHIR sync
# -----------------------------------------------------------------------------

# Dead-letter queue for failed messages
resource "aws_sqs_queue" "biogram_dlq" {
  name                              = "biogram_dlq"
  message_retention_seconds         = 1209600 # 14 days (maximum)
  kms_master_key_id                 = aws_kms_key.main.arn
  kms_data_key_reuse_period_seconds = 300

  tags = {
    Name      = "biogram_dlq"
    DataClass = "phi"
  }
}

# Main queue
resource "aws_sqs_queue" "biogram" {
  name                              = "biogram"
  visibility_timeout_seconds        = 300    # 5 minutes
  message_retention_seconds         = 345600 # 4 days
  kms_master_key_id                 = aws_kms_key.main.arn
  kms_data_key_reuse_period_seconds = 300

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.biogram_dlq.arn
    maxReceiveCount     = 3
  })

  tags = {
    Name      = "biogram"
    DataClass = "phi"
  }
}

# SQS queue policy - restrict access to the owning account
resource "aws_sqs_queue_policy" "biogram" {
  queue_url = aws_sqs_queue.biogram.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowAccountAccess"
        Effect = "Allow"
        Principal = {
          AWS = "arn:aws:iam::${local.account_id}:root"
        }
        Action   = "sqs:*"
        Resource = aws_sqs_queue.biogram.arn
      }
    ]
  })
}
