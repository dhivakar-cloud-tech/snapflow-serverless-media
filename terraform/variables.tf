variable "project_name" {
  description = "Base name prefix for all SnapFlow AWS resources"
  type        = string
  default     = "snapflow"
}

variable "environment" {
  description = "Deployment environment (dev, prod)"
  type        = string
  default     = "dev"
}

variable "aws_region" {
  description = "AWS region to deploy SnapFlow"
  type        = string
  default     = "ap-southeast-2"
}

variable "ttl_days" {
  description = "Number of days before demo uploads auto-expire via DynamoDB TTL and S3 lifecycle"
  type        = number
  default     = 7
}
