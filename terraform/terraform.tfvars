# -----------------------------------------------------------------------------
# Biogram-in-a-Box Terraform Configuration
# Copy this file to terraform.tfvars and update values
# -----------------------------------------------------------------------------

# Required: Environment name (dev, staging, or prod)
environment = "prod"

# Optional: Project name (used in resource naming)
project = "biogram"

# Optional: AWS region
aws_region = "us-west-2"

# -----------------------------------------------------------------------------
# Networking (optional - defaults are usually fine)
# -----------------------------------------------------------------------------

# vpc_cidr = "10.0.0.0/16"
# availability_zones   = ["us-west-2a", "us-west-2b"]
# private_subnet_cidrs = ["10.0.1.0/24", "10.0.2.0/24"]
# public_subnet_cidrs  = ["10.0.101.0/24", "10.0.102.0/24"]

# -----------------------------------------------------------------------------
# Compute (optional)
# -----------------------------------------------------------------------------

# instance_type   = "t3.micro"
# ebs_volume_size = 30

# -----------------------------------------------------------------------------
# Logging (optional)
# -----------------------------------------------------------------------------

# log_retention_days = 365
# enable_flow_logs   = true

# -----------------------------------------------------------------------------
# Compliance Monitoring (optional)
# -----------------------------------------------------------------------------

# Enable AWS Config with HIPAA conformance pack (~$70/month ongoing cost)
# enable_config = true

# -----------------------------------------------------------------------------
# Alerts (optional but recommended for production)
# -----------------------------------------------------------------------------

# enable_sns_alerts = true
# alert_email       = "alerts@example.com"

# -----------------------------------------------------------------------------
# Additional Tags (optional)
# -----------------------------------------------------------------------------

# tags = {
#   Owner       = "your-team"
#   CostCenter  = "healthcare"
#   Application = "biogram"
# }
