# -----------------------------------------------------------------------------
# DynamoDB Table for Patient Sync State
# Tracks last sync time and S3 path for each patient
# -----------------------------------------------------------------------------

resource "aws_dynamodb_table" "fhir" {
  name         = local.dynamodb_table_name
  billing_mode = "PAY_PER_REQUEST" # On-demand for variable workloads

  # Primary key
  hash_key = "patient_id"

  attribute {
    name = "patient_id"
    type = "S"
  }

  # Enable point-in-time recovery for data protection
  point_in_time_recovery {
    enabled = true
  }

  # Enable deletion protection to prevent accidental deletion
  deletion_protection_enabled = true

  # Server-side encryption with AWS managed key
  # Note: DynamoDB SSE with CMK requires additional setup
  server_side_encryption {
    enabled = true
  }

  tags = {
    Name        = local.dynamodb_table_name
    DataClass   = "phi"
    Description = "Patient FHIR sync state"
  }
}
