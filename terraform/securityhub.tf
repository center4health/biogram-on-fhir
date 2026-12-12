# -----------------------------------------------------------------------------
# AWS Security Hub
# Centralized security findings and compliance checks
# -----------------------------------------------------------------------------

resource "aws_securityhub_account" "main" {
  count = var.enable_securityhub ? 1 : 0

  auto_enable_controls = true
}

# Enable AWS Foundational Security Best Practices standard
resource "aws_securityhub_standards_subscription" "aws_foundational" {
  count         = var.enable_securityhub ? 1 : 0
  standards_arn = "arn:aws:securityhub:${local.region}::standards/aws-foundational-security-best-practices/v/1.0.0"

  depends_on = [aws_securityhub_account.main]
}
