# -----------------------------------------------------------------------------
# AWS Systems Manager
# Block public sharing of SSM documents (Security Hub SSM.4)
# -----------------------------------------------------------------------------

resource "aws_ssm_service_setting" "block_public_sharing" {
  setting_id    = "/ssm/documents/console/public-sharing-permission"
  setting_value = "Disable"
}
