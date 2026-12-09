# =============================================================================
# Packaging ZIP-based Python 3.12 Lambdas (Zero Docker / Zero ECR)
# =============================================================================
data "archive_file" "upload_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../backend/upload_lambda"
  output_path = "${path.module}/.build/upload_lambda.zip"
}

data "archive_file" "list_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../backend/list_lambda"
  output_path = "${path.module}/.build/list_lambda.zip"
}

# Worker Lambda includes Linux Pillow wheel built via scripts/build_worker_lambda.ps1
data "archive_file" "worker_zip" {
  type        = "zip"
  source_dir  = "${path.module}/../build/worker_lambda"
  output_path = "${path.module}/.build/worker_lambda.zip"
}

# =============================================================================
# Shared Lambda Trust Policy
# =============================================================================
data "aws_iam_policy_document" "lambda_assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# =============================================================================
# 1. Upload Lambda (Least-Privilege: PutObject on Raw S3 + PutItem on DynamoDB)
# =============================================================================
resource "aws_iam_role" "upload_lambda" {
  name               = "${local.name_prefix}-upload-lambda-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy_attachment" "upload_logs" {
  role       = aws_iam_role.upload_lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "upload_least_privilege" {
  name = "upload-s3-ddb-policy"
  role = aws_iam_role.upload_lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = ["${aws_s3_bucket.raw.arn}/raw/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:PutItem"]
        Resource = [aws_dynamodb_table.media.arn]
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "upload_lambda" {
  name              = "/aws/lambda/${local.name_prefix}-upload"
  retention_in_days = 1
}

resource "aws_lambda_function" "upload" {
  function_name    = "${local.name_prefix}-upload"
  role             = aws_iam_role.upload_lambda.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.upload_zip.output_path
  source_code_hash = data.archive_file.upload_zip.output_base64sha256
  memory_size      = 128
  timeout          = 10

  environment {
    variables = {
      RAW_BUCKET     = aws_s3_bucket.raw.bucket
      DDB_TABLE_NAME = aws_dynamodb_table.media.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.upload_lambda]
}

# =============================================================================
# 2. Worker Lambda (Least-Privilege: SQS Read + Raw Get + Processed Put + DDB Update)
# =============================================================================
resource "aws_iam_role" "worker_lambda" {
  name               = "${local.name_prefix}-worker-lambda-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy_attachment" "worker_logs" {
  role       = aws_iam_role.worker_lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "worker_least_privilege" {
  name = "worker-sqs-s3-ddb-policy"
  role = aws_iam_role.worker_lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes"
        ]
        Resource = [aws_sqs_queue.processing.arn]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = ["${aws_s3_bucket.raw.arn}/raw/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = ["${aws_s3_bucket.processed.arn}/processed/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:UpdateItem"]
        Resource = [aws_dynamodb_table.media.arn]
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "worker_lambda" {
  name              = "/aws/lambda/${local.name_prefix}-worker"
  retention_in_days = 1
}

resource "aws_lambda_function" "worker" {
  function_name    = "${local.name_prefix}-worker"
  role             = aws_iam_role.worker_lambda.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.worker_zip.output_path
  source_code_hash = data.archive_file.worker_zip.output_base64sha256
  memory_size      = 512
  timeout          = 30

  environment {
    variables = {
      PROCESSED_BUCKET  = aws_s3_bucket.processed.bucket
      DDB_TABLE_NAME    = aws_dynamodb_table.media.name
      CLOUDFRONT_DOMAIN = aws_cloudfront_distribution.main.domain_name
    }
  }

  depends_on = [aws_cloudwatch_log_group.worker_lambda]
}

resource "aws_lambda_event_source_mapping" "sqs_to_worker" {
  event_source_arn        = aws_sqs_queue.processing.arn
  function_name           = aws_lambda_function.worker.arn
  batch_size              = 5
  function_response_types = ["ReportBatchItemFailures"]
}

# =============================================================================
# 3. List / Status Lambda (Least-Privilege: Read/Delete User Items in DynamoDB)
# =============================================================================
resource "aws_iam_role" "list_lambda" {
  name               = "${local.name_prefix}-list-lambda-role"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy_attachment" "list_logs" {
  role       = aws_iam_role.list_lambda.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "list_least_privilege" {
  name = "list-ddb-read-policy"
  role = aws_iam_role.list_lambda.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:Query",
          "dynamodb:GetItem",
          "dynamodb:DeleteItem"
        ]
        Resource = [aws_dynamodb_table.media.arn]
      }
    ]
  })
}

resource "aws_cloudwatch_log_group" "list_lambda" {
  name              = "/aws/lambda/${local.name_prefix}-list"
  retention_in_days = 1
}

resource "aws_lambda_function" "list" {
  function_name    = "${local.name_prefix}-list"
  role             = aws_iam_role.list_lambda.arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.list_zip.output_path
  source_code_hash = data.archive_file.list_zip.output_base64sha256
  memory_size      = 128
  timeout          = 10

  environment {
    variables = {
      DDB_TABLE_NAME = aws_dynamodb_table.media.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.list_lambda]
}
