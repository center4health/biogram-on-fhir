# -----------------------------------------------------------------------------
# AWS Network Firewall
# Domain-based egress filtering - allowlist only
# -----------------------------------------------------------------------------

resource "aws_networkfirewall_firewall" "main" {
  name                = "${local.name_prefix}-firewall"
  firewall_policy_arn = aws_networkfirewall_firewall_policy.main.arn
  vpc_id              = aws_vpc.main.id

  dynamic "subnet_mapping" {
    for_each = aws_subnet.firewall[*].id
    content {
      subnet_id = subnet_mapping.value
    }
  }

  tags = {
    Name = "${local.name_prefix}-firewall"
  }
}

# -----------------------------------------------------------------------------
# Firewall Policy
# Default action: drop all traffic not matched by rules
# -----------------------------------------------------------------------------

resource "aws_networkfirewall_firewall_policy" "main" {
  name = "${local.name_prefix}-firewall-policy"

  firewall_policy {
    stateless_default_actions          = ["aws:forward_to_sfe"]
    stateless_fragment_default_actions = ["aws:forward_to_sfe"]

    stateful_engine_options {
      rule_order = "STRICT_ORDER"
    }

    stateful_rule_group_reference {
      priority     = 100
      resource_arn = aws_networkfirewall_rule_group.domain_allowlist.arn
    }

    stateful_default_actions = ["aws:drop_established", "aws:alert_established"]
  }

  tags = {
    Name = "${local.name_prefix}-firewall-policy"
  }
}

# -----------------------------------------------------------------------------
# Domain Allowlist Rule Group
# Only permits TLS traffic to whitelisted domains
# -----------------------------------------------------------------------------

resource "aws_networkfirewall_rule_group" "domain_allowlist" {
  capacity = 100
  name     = "${local.name_prefix}-domain-allowlist"
  type     = "STATEFUL"

  rule_group {
    rule_variables {
      ip_sets {
        key = "HOME_NET"
        ip_set {
          definition = [var.vpc_cidr]
        }
      }
    }

    rules_source {
      rules_string = <<-EOT
        # Allow TLS to Epic FHIR API
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".epichosted.com"; endswith; msg:"Allow epichosted.com"; sid:100; rev:1;)

        # Allow TLS to GitHub
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".github.com"; endswith; msg:"Allow github.com"; sid:200; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; content:"github.com"; startswith; endswith; msg:"Allow github.com apex"; sid:201; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".githubusercontent.com"; endswith; msg:"Allow githubusercontent.com"; sid:202; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".githubassets.com"; endswith; msg:"Allow githubassets.com"; sid:203; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".github.io"; endswith; msg:"Allow github.io"; sid:204; rev:1;)

        # Allow TLS to AWS services (for services without VPC endpoints)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".amazonaws.com"; endswith; msg:"Allow amazonaws.com"; sid:300; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".amazon.com"; endswith; msg:"Allow amazon.com"; sid:301; rev:1;)

        # Allow TLS to astral.sh (uv Python package manager installer)
        pass tls $HOME_NET any -> any 443 (tls.sni; content:"astral.sh"; startswith; endswith; msg:"Allow astral.sh apex"; sid:400; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".astral.sh"; endswith; msg:"Allow astral.sh"; sid:401; rev:1;)

        # Allow TLS to PyPI (Python packages)
        pass tls $HOME_NET any -> any 443 (tls.sni; content:"pypi.org"; startswith; endswith; msg:"Allow pypi.org apex"; sid:500; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".pypi.org"; endswith; msg:"Allow pypi.org"; sid:501; rev:1;)
        pass tls $HOME_NET any -> any 443 (tls.sni; dotprefix; content:".pythonhosted.org"; endswith; msg:"Allow pythonhosted.org"; sid:502; rev:1;)

        # Drop everything else (explicit drop for logging)
        drop tls $HOME_NET any -> any any (msg:"Drop all other TLS"; sid:999; rev:1;)
        drop tcp $HOME_NET any -> any any (msg:"Drop all other TCP"; sid:998; rev:1;)
        drop ip $HOME_NET any -> any any (msg:"Drop all other IP"; sid:997; rev:1;)
      EOT
    }

    stateful_rule_options {
      rule_order = "STRICT_ORDER"
    }
  }

  tags = {
    Name = "${local.name_prefix}-domain-allowlist"
  }
}

# -----------------------------------------------------------------------------
# CloudWatch Log Group for Firewall Alerts
# -----------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "firewall" {
  name              = "/${var.project}/${var.environment}/network-firewall"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.main.arn

  tags = {
    Name = "${local.name_prefix}-firewall-logs"
  }
}

resource "aws_networkfirewall_logging_configuration" "main" {
  firewall_arn = aws_networkfirewall_firewall.main.arn

  logging_configuration {
    log_destination_config {
      log_destination = {
        logGroup = aws_cloudwatch_log_group.firewall.name
      }
      log_destination_type = "CloudWatchLogs"
      log_type             = "ALERT"
    }
  }
}
