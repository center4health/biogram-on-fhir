locals {
  # Naming convention: {project}-{resource}-{environment}
  name_prefix = "${var.project}-${var.environment}"

  # Account and region info
  account_id = data.aws_caller_identity.current.account_id
  region     = data.aws_region.current.name

  # Resource names
  vpc_name             = "${local.name_prefix}-vpc"
  kms_alias            = "alias/${local.name_prefix}"
  data_bucket_name     = "${local.name_prefix}-fhir-data-${local.account_id}"
  logs_bucket_name     = "${local.name_prefix}-logs-${local.account_id}"
  dynamodb_table_name  = "${local.name_prefix}-fhir"
  secret_name          = "${local.name_prefix}-fhir-credentials"
  ec2_role_name        = "${local.name_prefix}-ec2-role"
  instance_name        = "${local.name_prefix}-sync"
  log_group_app        = "/${var.project}/${var.environment}/application"
  log_group_cloudtrail = "/${var.project}/${var.environment}/cloudtrail"
  log_group_flow_logs  = "/${var.project}/${var.environment}/vpc-flow-logs"
  config_role_name     = "${local.name_prefix}-config-role"
  config_recorder_name = "${local.name_prefix}-config-recorder"

  # Common tags merged with user-provided tags
  common_tags = merge(var.tags, {
    Project     = var.project
    Environment = var.environment
  })
}
