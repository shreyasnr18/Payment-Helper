terraform {
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

provider "aws" {
  region = "us-east-1"
}

resource "aws_s3_bucket" "kyc_verified" {
  bucket = "sentinel-kyc-verified"
}

resource "aws_dynamodb_table" "entity_graph" {
  name         = "sentinel-entity-graph"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"
  attribute { name = "PK" type = "S" }
  attribute { name = "SK" type = "S" }
}

resource "aws_dynamodb_table" "control_plane" {
  name         = "sentinel-control-plane"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "control_key"
  attribute { name = "control_key" type = "S" }
}

resource "aws_iam_role" "ai_worker_role" {
  name = "Role-Sentinel-AI-Worker"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "https://amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy" "airgap_deny_control_plane" {
  name = "DenyControlPlaneAccess"
  role = aws_iam_role.ai_worker_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{ Effect = "Deny", Action = "dynamodb:*", Resource = aws_dynamodb_table.control_plane.arn }]
  })
}
