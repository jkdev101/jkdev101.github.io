---
title: How to Build a Serverless REST API with AWS Lambda, API Gateway, and Terraform
description: Learn how to architect, code, and deploy a production-ready serverless
  REST API on AWS using Node.js and Infrastructure as Code with Terraform.
category: tech-tutorials
date: '2026-11-30'
tags:
- AWS
- Terraform
- Serverless
- Nodejs
- DevOps
---

# How to Build a Serverless REST API with AWS Lambda, API Gateway, and Terraform

Serverless architecture allows developers to build and run applications without managing infrastructure. By combining **AWS Lambda**, **Amazon API Gateway**, and **Terraform**, you can create an auto-scaling, pay-per-use REST API managed entirely through Infrastructure as Code (IaC).

In this guide, you will build a production-ready Node.js REST API deployed via Terraform. We will use AWS HTTP APIs (API Gateway v2) for lower latency and cost compared to traditional REST APIs.

---

## Architecture Overview

1. **Client Request**: Sent to an HTTP API Endpoint managed by API Gateway.
2. **Routing & Integration**: API Gateway passes the HTTP request payload to an AWS Lambda function.
3. **Execution**: The Node.js Lambda function processes the request and returns a structured JSON response.
4. **Infrastructure Management**: All resources are provisioned deterministically using Terraform.

---

## Prerequisites

Before starting, ensure you have the following installed and configured:

* **Node.js** (v18.x or later) and **npm**
* **Terraform** (v1.5.0 or later)
* **AWS CLI** configured with appropriate permissions (`aws configure`)
* An active **AWS Account**

---

## Step 1: Set Up the Project Structure

Create a root directory for your project containing two separate folders: one for the Lambda application logic and one for the Terraform IaC configuration.

```bash
mkdir -p serverless-api/{src,terraform}
cd serverless-api
```

Your project layout will look like this:

```text
serverless-api/
├── src/
│   └── index.js
└── terraform/
    ├── main.tf
    ├── outputs.tf
    └── variables.tf
```

---

## Step 2: Write the Node.js API Handler

Create the API endpoint logic inside `src/index.js`. This function processes incoming API Gateway events, handles routes, and returns structured HTTP responses.

```javascript
// src/index.js

exports.handler = async (event) => {
  console.log("Event payload:", JSON.stringify(event, null, 2));

  const routeKey = `${event.requestContext.http.method} ${event.requestContext.http.path}`;

  let statusCode = 200;
  let responseBody = {};

  switch (routeKey) {
    case "GET /health":
      responseBody = {
        status: "healthy",
        timestamp: new Date().toISOString()
      };
      break;

    case "GET /items":
      responseBody = {
        data: [
          { id: "1", name: "Serverless Handbook", price: 29.99 },
          { id: "2", name: "Terraform Deep Dive", price: 39.99 }
        ]
      };
      break;

    default:
      statusCode = 404;
      responseBody = { error: "Route not found" };
  }

  return {
    statusCode,
    headers: {
      "Content-Type": "application/json",
      "Access-Control-Allow-Origin": "*"
    },
    body: JSON.stringify(responseBody)
  };
};
```

---

## Step 3: Write the Terraform Infrastructure Code

Navigate to the `terraform/` directory to define the cloud infrastructure.

### 1. Variables Definition (`terraform/variables.tf`)

```hcl
variable "aws_region" {
  type        = string
  default     = "us-east-1"
  description = "AWS region for deployment"
}

variable "environment" {
  type        = string
  default     = "dev"
  description = "Deployment environment name"
}
```

### 2. Infrastructure Configuration (`terraform/main.tf`)

This file defines the AWS provider, packages the Node.js source code into a `.zip` archive, sets up the IAM execution role, configures the Lambda function, and builds the API Gateway integration.

```hcl
terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# Package the Lambda code
data "archive_file" "lambda_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/lambda.zip"
}

# IAM Role for AWS Lambda
resource "aws_iam_role" "lambda_exec" {
  name = "serverless_api_exec_role_${var.environment}"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

# Attach CloudWatch Logging Policy
resource "aws_iam_role_policy_attachment" "lambda_logs" {
  role       = aws_iam_role.lambda_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

# AWS Lambda Function
resource "aws_lambda_function" "api_function" {
  filename         = data.archive_file.lambda_zip.output_path
  function_name    = "serverless-api-${var.environment}"
  role             = aws_iam_role.lambda_exec.arn
  handler          = "index.handler"
  runtime          = "nodejs18.x"
  source_code_hash = data.archive_file.lambda_zip.output_base64sha256

  environment {
    variables = {
      NODE_ENV = var.environment
    }
  }
}

# CloudWatch Log Group for Lambda
resource "aws_cloudwatch_log_group" "lambda_logs" {
  name              = "/aws/lambda/${aws_lambda_function.api_function.function_name}"
  retention_in_days = 14
}

# API Gateway (HTTP API v2)
resource "aws_apigatewayv2_api" "http_api" {
  name          = "serverless-http-api-${var.environment}"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http_api.id
  name        = "$default"
  auto_deploy = true
}

# Lambda Integration
resource "aws_apigatewayv2_integration" "lambda_integration" {
  api_id           = aws_apigatewayv2_api.http_api.id
  integration_type = "AWS_PROXY"
  integration_uri  = aws_lambda_function.api_function.invoke_arn
  payload_format_version = "2.0"
}

# Routes
resource "aws_apigatewayv2_route" "health_check" {
  api_id    = aws_apigatewayv2_api.http_api.id
  route_key = "GET /health"
  target    = "integrations/${aws_apigatewayv2_integration.lambda_integration.id}"
}

resource "aws_apigatewayv2_route" "get_items" {
  api_id    = aws_apigatewayv2_api.http_api.id
  route_key = "GET /items"
  target    = "integrations/${aws_apigatewayv2_integration.lambda_integration.id}"
}

# Permission for API Gateway to invoke Lambda
resource "aws_lambda_permission" "api_gw" {
  statement_id  = "AllowExecutionFromAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api_function.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http_api.execution_arn}/*/*"
}
```

### 3. Output Configuration (`terraform/outputs.tf`)

```hcl
output "base_url" {
  description = "Base URL for the HTTP API Gateway endpoint"
  value       = aws_apigatewayv2_stage.default.invoke_url
}
```

---

## Step 4: Deploy and Verify

Follow these commands to initialize Terraform, review the execution plan, and apply the infrastructure provisioning.

```bash
cd terraform/

# Initialize working directory
terraform init

# Preview infrastructure changes
terraform plan

# Provision resources
terraform apply -auto-approve
```

After deployment completes, Terraform outputs the `base_url`. Test your endpoints using `curl`:

```bash
# Test Health Endpoint
curl -i https://<your-api-id>.execute-api.us-east-1.amazonaws.com/health

# Test Items Endpoint
curl -i https://<your-api-id>.execute-api.us-east-1.amazonaws.com/items
```

---

## Architecture Comparison: Serverless vs. Containerized API

| Feature | AWS Lambda + API Gateway (Serverless) | AWS ECS Fargate (Containers) |
| :--- | :--- | :--- |
| **Scaling** | Instantly scales per request (0 to thousands) | Scales based on metric thresholds (CPU/RAM) |
| **Cost Model** | Pay per millisecond of execution time | Pay per allocated vCPU/GB hour |
| **Idle Cost** | $0 when inactive | Continuous baseline running cost |
| **Cold Starts** | Minimal (Node.js runtime ~100-300ms) | None once container task is running |
| **Maintenance** | Zero OS or container runtime patching | Container base image maintenance required |

---

## Production Best Practices

1. **Remote Terraform State**: Never keep `terraform.tfstate` solely on local disk. Configure an **Amazon S3 backend** with **DynamoDB locking** for team collaboration.
2. **Structured Logging**: Ensure Lambda outputs clean JSON logs so CloudWatch Logs Insights can easily parse metrics and exceptions.
3. **CORS Headers**: Restrict origin headers in `aws_apigatewayv2_api` CORS configuration rather than allowing `*` in security-critical production environments.
4. **Pruning Dependencies**: Bundle only essential production dependencies using `npm prune --production` or bundle tools like ESBuild to keep zip archives under 5MB for faster cold starts.

---

## Frequently Asked Questions

### Why use HTTP APIs instead of REST APIs in API Gateway?
AWS HTTP APIs (API Gateway v2) offer up to 71% cost reduction and significantly lower latency compared to REST APIs (API Gateway v1). Choose REST APIs only if you require native API key management, request validation, or AWS WAF integrations.

### How do I handle environment-specific configurations?
Use `.tfvars` files (e.g., `prod.tfvars`, `dev.tfvars`) along with Terraform Workspaces or separate backend state configurations to target different AWS environments safely.

### How do I clean up the infrastructure?
Run `terraform destroy` inside the `terraform/` folder to remove all provisioned resources (API Gateway, Lambda, IAM Roles, CloudWatch groups) cleanly and avoid unnecessary AWS charges.
