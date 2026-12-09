resource "random_id" "suffix" {
  byte_length = 4
}

locals {
  name_prefix = "${var.project_name}-${var.environment}"
  suffix      = random_id.suffix.hex
}

# =============================================================================
# 1. Private S3 Bucket — Frontend Static Assets (Served via CloudFront OAC)
# =============================================================================
resource "aws_s3_bucket" "frontend" {
  bucket        = "${local.name_prefix}-frontend-${local.suffix}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket                  = aws_s3_bucket.frontend.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# =============================================================================
# 2. Private S3 Bucket — Raw Uploads (Direct Browser Pre-Signed PUT Target)
# =============================================================================
resource "aws_s3_bucket" "raw" {
  bucket        = "${local.name_prefix}-raw-${local.suffix}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "raw" {
  bucket                  = aws_s3_bucket.raw.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_cors_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id

  cors_rule {
    allowed_headers = ["*"]
    allowed_methods = ["PUT", "HEAD"]
    allowed_origins = ["*"]
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "raw" {
  bucket = aws_s3_bucket.raw.id

  rule {
    id     = "expire-raw-uploads-after-1-day"
    status = "Enabled"

    filter {
      prefix = "raw/"
    }

    expiration {
      days = 1
    }
  }
}

# =============================================================================
# 3. Private S3 Bucket — Processed WebP Variants (Served via CloudFront OAC)
# =============================================================================
resource "aws_s3_bucket" "processed" {
  bucket        = "${local.name_prefix}-processed-${local.suffix}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "processed" {
  bucket                  = aws_s3_bucket.processed.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "processed" {
  bucket = aws_s3_bucket.processed.id

  rule {
    id     = "expire-user-processed-variants"
    status = "Enabled"

    filter {
      prefix = "processed/"
    }

    expiration {
      days = var.ttl_days
    }
  }
}

# =============================================================================
# 4. DynamoDB Table — On-Demand (PAY_PER_REQUEST) + Automatic TTL Expiry
# =============================================================================
resource "aws_dynamodb_table" "media" {
  name         = "${local.name_prefix}-media"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "user_id"
  range_key    = "image_id"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "image_id"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
