# =============================================================================
# Amazon SQS Standard Queue + Dead-Letter Queue (DLQ) + S3 Event Notification
# =============================================================================
resource "aws_sqs_queue" "dlq" {
  name                      = "${local.name_prefix}-processing-dlq"
  message_retention_seconds = 1209600 # 14 days
}

resource "aws_sqs_queue" "processing" {
  name                       = "${local.name_prefix}-processing-queue"
  visibility_timeout_seconds = 180 # 6x Worker Lambda timeout (30s)
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 10  # Long polling (cost-safe)

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}

data "aws_iam_policy_document" "sqs_allow_s3" {
  statement {
    sid    = "AllowS3RawBucketSendMessage"
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }

    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.processing.arn]

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_s3_bucket.raw.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "allow_s3" {
  queue_url = aws_sqs_queue.processing.id
  policy    = data.aws_iam_policy_document.sqs_allow_s3.json
}

resource "aws_s3_bucket_notification" "raw_upload_to_sqs" {
  bucket = aws_s3_bucket.raw.id

  queue {
    queue_arn     = aws_sqs_queue.processing.arn
    events        = ["s3:ObjectCreated:*"]
    filter_prefix = "raw/"
  }

  depends_on = [aws_sqs_queue_policy.allow_s3]
}

# CloudWatch Alarm on DLQ (Free Tier includes 10 alarms)
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${local.name_prefix}-dlq-messages-alarm"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 300
  statistic           = "Sum"
  threshold           = 1
  alarm_description   = "Triggers when failed SnapFlow image jobs land in the SQS Dead-Letter Queue"

  dimensions = {
    QueueName = aws_sqs_queue.dlq.name
  }
}
