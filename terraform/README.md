# Biogram-in-a-Box Terraform Infrastructure

HIPAA-eligible AWS infrastructure for the biogram reference design.

## Architecture Overview

```
                          Internet
                             │
                    ┌────────┴────────┐
                    │  Internet GW    │
                    │  (edge routes)  │
                    └────────┬────────┘
                             │
┌────────────────────────────┼──────────────────────────────────┐
│                           VPC                                 │
│                            │                                  │
│  ┌─────────────────────────┼───────────────────────────────┐  │
│  │  Firewall Subnets       │                               │  │
│  │               ┌─────────┴─────────┐                     │  │
│  │               │  Network Firewall │                     │  │
│  │               │  (domain allow-   │                     │  │
│  │               │   list egress)    │                     │  │
│  │               └─────────┬─────────┘                     │  │
│  └─────────────────────────┼───────────────────────────────┘  │
│                            │                                  │
│  ┌─────────────────────────┼───────────────────────────────┐  │
│  │  Public Subnets         │                               │  │
│  │               ┌─────────┴─────────┐                     │  │
│  │               │    NAT Gateway    │                     │  │
│  │               └─────────┬─────────┘                     │  │
│  └─────────────────────────┼───────────────────────────────┘  │
│                            │                                  │
│  ┌─────────────────────────┼───────────────────────────────┐  │
│  │  Private Subnets        │                               │  │
│  │               ┌─────────┴─────────┐                     │  │
│  │               │       EC2         │                     │  │
│  │               │    (no SSH)       │                     │  │
│  │               └─────────┬─────────┘                     │  │
│  │                         │                               │  │
│  │  VPC Endpoints ─────────┤                               │  │
│  │  S3 │ DynamoDB │ SSM │ KMS │ SQS │ Secrets │ Logs       │  │
│  └─────────────────────────────────────────────────────────┘  │
└───────────────────────────────────────────────────────────────┘
          │              │              │              │
    ┌───────────┐   ┌───────────┐  ┌───────────┐  ┌───────────┐
    │    S3     │   │ DynamoDB  │  │  Secrets  │  │  SQS      │
    │(encrypted)│   │(encrypted)│  │  Manager  │  │(encrypted)│
    └───────────┘   └───────────┘  └───────────┘  └───────────┘
```


## Prerequisites

1. **Create AWS Account**: Register the root user with physical MFA.
2. **Create Administrator**: Create administrative user(s) in IAM Identity Center.
3. **BAA**: Sign the Business Associate Agreement in AWS Artifact.
4. **AWS CLI**: Configure AWS CLI with credentions in AWS SSO portal.
```bash
export AWS_SECRET_ACCESS_KEY=
export AWS_AWS_SESSION_TOKEN=
```

5. **Terraform**: Install Terraform version 1.5.0 or later


## Quick Start
### 1. Configure Terraform

```bash
cd terraform/
```
Edit terraform.tfvars with your configuration

### 2. Deploy Infrastructure

```bash
terraform init
terraform apply
```

### 3. Configure FHIR Credentials

After deployment, populate the Secrets Manager secret with your FHIR credentials:

```bash
# Get the secret name from Terraform output
SECRET_NAME=$(terraform output -raw secret_name)

# Update the secret (replace values with your actual credentials)
aws secretsmanager put-secret-value \
  --secret-id $SECRET_NAME \
  --secret-string '{
    "auth_endpoint": "https://your-fhir-server.com/oauth/token",
    "fhir_endpoint": "https://your-fhir-server.com/api/FHIR/R4",
    "client_id": "your-client-id",
    "fhir_key": "-----BEGIN RSA PRIVATE KEY-----\n...\n-----END RSA PRIVATE KEY-----",
    "patient_list_ids": "list-id-1,list-id-2"
  }'
```

### 4. Deploy Application Code

Connect to the EC2 instance and deploy the application:

```bash
# Get the SSM connect command
terraform output ssm_connect_command

# Connect to instance
aws ssm start-session --target i-xxxxxxxxxxxxx

# On the instance, deploy your code
cd /opt/biogram
# Copy or git clone your application code here
```


## Security Features

| Feature | Implementation |
|---------|----------------|
| Encryption at rest | KMS CMK for S3, EBS, SQS, CloudWatch Logs, CloudTrail, Secrets Manager |
| Encryption in transit | TLS-only via bucket policies, VPC endpoints |
| Network isolation | Private subnets, no public IPs, no SSH |
| Egress filtering | AWS Network Firewall with domain allowlist (default deny) |
| Access management | SSM Session Manager only (no SSH, no bastion) |
| Audit logging | CloudTrail (with S3 data events), VPC Flow Logs, S3 access logs, Network Firewall alert logs |
| Least privilege | Scoped IAM policies per service, resource-level restrictions |
| Data protection | S3 versioning, DynamoDB PITR, DynamoDB deletion protection |
| Alerting | CloudWatch alarms with optional SNS email notifications |


## Cost Estimate

| Resource | Estimated Monthly Cost |
|----------|----------------------|
| EC2 t3.micro | ~$8 |
| NAT Gateway | ~$32 + data transfer |
| AWS Network Firewall | ~$285 + data processing |
| VPC Endpoints (7 interface) | ~$49 |
| S3 + DynamoDB | ~$5 |
| SQS | <$1 |
| CloudWatch/CloudTrail | ~$5 |
| **Total** | **~$385-400/month** |


### Destroying Infrastructure

```bash
# WARNING: This will delete all resources including data!
# Ensure you have backups before proceeding

# In console:
# Remove deletion protection from DynamoDB (required)
# Empty the S3 buckets (required)

# Destroy
terraform destroy
```

## References

- [AWS HIPAA Compliance](https://aws.amazon.com/compliance/hipaa-compliance/)
- [Terraform AWS Provider](https://registry.terraform.io/providers/hashicorp/aws/latest)
