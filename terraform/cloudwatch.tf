# -----------------------------------------------------------------------------
# CloudWatch Log Groups
# -----------------------------------------------------------------------------

# Application log group
resource "aws_cloudwatch_log_group" "app" {
  name              = local.log_group_app
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.main.arn

  tags = {
    Name = local.log_group_app
  }
}

# CloudTrail log group
resource "aws_cloudwatch_log_group" "cloudtrail" {
  name              = local.log_group_cloudtrail
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.main.arn

  tags = {
    Name = local.log_group_cloudtrail
  }
}

# -----------------------------------------------------------------------------
# SNS Topic for Alerts (optional)
# -----------------------------------------------------------------------------

resource "aws_sns_topic" "alerts" {
  count = var.enable_sns_alerts ? 1 : 0

  name              = "${local.name_prefix}-alerts"
  kms_master_key_id = aws_kms_key.main.id

  tags = {
    Name = "${local.name_prefix}-alerts"
  }
}

resource "aws_sns_topic_subscription" "email" {
  count = var.enable_sns_alerts && var.alert_email != "" ? 1 : 0

  topic_arn = aws_sns_topic.alerts[0].arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# -----------------------------------------------------------------------------
# CloudWatch Alarms
# -----------------------------------------------------------------------------

# Alarm: Sync job errors
resource "aws_cloudwatch_metric_alarm" "sync_errors" {
  alarm_name          = "${local.name_prefix}-sync-errors"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "ErrorCount"
  namespace           = "${var.project}/${var.environment}"
  period              = 300 # 5 minutes
  statistic           = "Sum"
  threshold           = 1
  alarm_description   = "Biogram sync job encountered errors"
  treat_missing_data  = "notBreaching"

  dimensions = {
    LogGroup = aws_cloudwatch_log_group.app.name
  }

  alarm_actions = var.enable_sns_alerts ? [aws_sns_topic.alerts[0].arn] : []
  ok_actions    = var.enable_sns_alerts ? [aws_sns_topic.alerts[0].arn] : []

  tags = {
    Name = "${local.name_prefix}-sync-errors"
  }
}

# Alarm: EC2 status check failed
resource "aws_cloudwatch_metric_alarm" "ec2_status" {
  alarm_name          = "${local.name_prefix}-ec2-status"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 2
  metric_name         = "StatusCheckFailed"
  namespace           = "AWS/EC2"
  period              = 300 # 5 minutes
  statistic           = "Maximum"
  threshold           = 1
  alarm_description   = "EC2 instance status check failed"
  treat_missing_data  = "breaching"

  dimensions = {
    InstanceId = aws_instance.sync.id
  }

  alarm_actions = var.enable_sns_alerts ? [aws_sns_topic.alerts[0].arn] : []
  ok_actions    = var.enable_sns_alerts ? [aws_sns_topic.alerts[0].arn] : []

  tags = {
    Name = "${local.name_prefix}-ec2-status"
  }
}

# Metric filter for error detection in logs
resource "aws_cloudwatch_log_metric_filter" "sync_errors" {
  name           = "${local.name_prefix}-sync-error-filter"
  pattern        = "ERROR"
  log_group_name = aws_cloudwatch_log_group.app.name

  metric_transformation {
    name          = "ErrorCount"
    namespace     = "${var.project}/${var.environment}"
    value         = "1"
    default_value = "0"
  }
}
