output "cloudfront_url" {
  description = "Live HTTPS URL for SnapFlow via CloudFront OAC"
  value       = "https://${aws_cloudfront_distribution.main.domain_name}"
}

output "cloudfront_domain_name" {
  description = "CloudFront distribution domain name"
  value       = aws_cloudfront_distribution.main.domain_name
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID (for cache invalidation in CI/CD)"
  value       = aws_cloudfront_distribution.main.id
}

output "api_gateway_url" {
  description = "HTTP API Gateway endpoint URL"
  value       = aws_apigatewayv2_api.http_api.api_endpoint
}

output "cognito_user_pool_id" {
  description = "Amazon Cognito User Pool ID"
  value       = aws_cognito_user_pool.main.id
}

output "cognito_client_id" {
  description = "Amazon Cognito Web App Client ID"
  value       = aws_cognito_user_pool_client.web.id
}

output "frontend_bucket_name" {
  description = "Private S3 bucket for frontend files"
  value       = aws_s3_bucket.frontend.bucket
}

output "raw_bucket_name" {
  description = "Private S3 bucket for direct Pre-Signed PUT uploads"
  value       = aws_s3_bucket.raw.bucket
}

output "processed_bucket_name" {
  description = "Private S3 bucket for resized WebP assets"
  value       = aws_s3_bucket.processed.bucket
}

output "sqs_queue_url" {
  description = "SQS Standard processing queue URL"
  value       = aws_sqs_queue.processing.url
}

output "sqs_dlq_url" {
  description = "SQS Dead-Letter Queue URL"
  value       = aws_sqs_queue.dlq.url
}

output "dynamodb_table_name" {
  description = "DynamoDB media metadata table name"
  value       = aws_dynamodb_table.media.name
}
