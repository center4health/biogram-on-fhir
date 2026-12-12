# -----------------------------------------------------------------------------
# Secrets Manager Secret for FHIR Credentials
# Stores OAuth credentials and RSA private key
# -----------------------------------------------------------------------------

resource "aws_secretsmanager_secret" "fhir_credentials" {
  name        = local.secret_name
  description = "FHIR server OAuth credentials for ${var.project}"
  kms_key_id  = aws_kms_key.main.arn

  # Allow recovery for 7 days (minimum) if accidentally deleted
  recovery_window_in_days = 7

  tags = {
    Name        = local.secret_name
    DataClass   = "credentials"
    Description = "FHIR OAuth credentials"
  }
}

# Placeholder secret value - must be populated manually after deployment
# This prevents credentials from being stored in Terraform state
resource "aws_secretsmanager_secret_version" "fhir_credentials_placeholder" {
  secret_id = aws_secretsmanager_secret.fhir_credentials.id

  secret_string = jsonencode({
    auth_endpoint    = "REPLACE_ME"
    fhir_endpoint    = "REPLACE_ME"
    client_id        = "REPLACE_ME"
    fhir_key         = "REPLACE_ME"
    patient_list_ids = "REPLACE_ME"
  })

  lifecycle {
    # Ignore changes to the secret value after initial creation
    # This allows manual updates without Terraform overwriting them
    ignore_changes = [secret_string]
  }
}
