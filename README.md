# Biogram-on-FHIR
Interoperable reference design for automated biogram generation and reporting. 

## Overview
This repository leverages a backend FHIR application to identify recently discharged patients and gather their new microbiology results. The system runs daily on a cron job enabling near-realtime biogram creation and syndromic surveillance.

## To-Do
- Infrastructure as Code to create AWS environment
- Bug/Drug mapping and biogram generation 

## Requirements
- AWS Account
- Backend FHIR Application

## Configuration

Create a `.env` file with the following variables:

```bash
# Required
AUTH_ENDPOINT=https://your-fhir-server/oauth2/token
FHIR_ENDPOINT=https://your-fhir-server/api/FHIR/R4
CLIENT_ID=your-client-id
FHIR_KEY="-----BEGIN RSA PRIVATE KEY-----
...your private key...
-----END RSA PRIVATE KEY-----"
PATIENT_LIST_IDS=your-patient-list-identifier,your-other-patient-list-identifier
S3_BUCKET=your-data-bucket-name  # terraform output data_bucket_name
SQS_QUEUE_URL=https://sqs.us-west-2.amazonaws.com/123456789/your-queue  # terraform output sqs_queue_url

# Optional
DYNAMODB_TABLE=fhir  # defaults to 'fhir'
```

## Installation

```bash
uv sync
sudo bash ./install.sh
```

## Usage

```bash
python main.py
```

## AI Disclaimer
Claude Code (Opus 4.5) was used to write some limited sections of this repository. All code and documentation was reviewed and verified by AB.
