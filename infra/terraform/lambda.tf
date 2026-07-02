# Receiver Lambda (FR1) + its API Gateway is defined in apigateway.tf.
# The deployment zip contains the contents of src/ingestion/webhook_receiver at
# its root, so the handler is "handler.lambda_handler".

data "archive_file" "receiver" {
  type        = "zip"
  source_dir  = "${path.module}/../../src/ingestion/webhook_receiver"
  output_path = "${path.module}/build/webhook_receiver.zip"
  excludes    = ["__pycache__", "requirements.txt"]
}

resource "aws_cloudwatch_log_group" "receiver" {
  name              = "/aws/lambda/${local.name_prefix}-webhook-receiver"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.data.arn
}

resource "aws_lambda_function" "receiver" {
  function_name    = "${local.name_prefix}-webhook-receiver"
  role             = aws_iam_role.receiver_lambda.arn
  runtime          = "python3.11"
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.receiver.output_path
  source_code_hash = data.archive_file.receiver.output_base64sha256
  timeout          = 15
  memory_size      = 256

  environment {
    variables = {
      LANDING_BUCKET              = aws_s3_bucket.this["landing"].id
      LANDING_PREFIX              = var.landing_prefix
      DLQ_URL                     = aws_sqs_queue.webhook_dlq.url
      SIGNING_KEY_SECRET_ARN      = aws_secretsmanager_secret.calendly_signing_key.arn
      VERIFY_SIGNATURE            = tostring(var.verify_signature)
      SIGNATURE_TOLERANCE_SECONDS = tostring(var.signature_tolerance_seconds)
      LOG_LEVEL                   = var.lambda_log_level
    }
  }

  depends_on = [aws_cloudwatch_log_group.receiver]
}
