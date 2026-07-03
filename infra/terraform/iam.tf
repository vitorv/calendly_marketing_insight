# ---------------------------------------------------------------------------
# IAM — least-privilege roles for the receiver Lambda and the Glue jobs.
# ---------------------------------------------------------------------------

# --- Receiver Lambda role ----------------------------------------------------

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "receiver_lambda" {
  name               = "${local.name_prefix}-receiver-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "receiver_lambda" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.receiver.arn}:*"]
  }

  statement {
    sid       = "LandRawEvents"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.this["landing"].arn}/${var.landing_prefix}/*"]
  }

  statement {
    sid       = "DeadLetter"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.webhook_dlq.arn]
  }

  statement {
    sid       = "ReadSigningKey"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [aws_secretsmanager_secret.calendly_signing_key.arn]
  }

  statement {
    sid       = "UseCmk"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.data.arn]
  }
}

resource "aws_iam_role_policy" "receiver_lambda" {
  name   = "${local.name_prefix}-receiver-lambda"
  role   = aws_iam_role.receiver_lambda.id
  policy = data.aws_iam_policy_document.receiver_lambda.json
}

# --- Glue job role -----------------------------------------------------------

data "aws_iam_policy_document" "glue_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["glue.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "glue" {
  name               = "${local.name_prefix}-glue"
  assume_role_policy = data.aws_iam_policy_document.glue_assume.json
}

# Baseline Glue permissions (CloudWatch logs, Glue catalog scaffolding).
resource "aws_iam_role_policy_attachment" "glue_service" {
  role       = aws_iam_role.glue.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
}

data "aws_iam_policy_document" "glue" {
  statement {
    sid = "MedallionAndArtifactsReadWrite"
    actions = [
      "s3:GetObject",
      "s3:PutObject",
      "s3:DeleteObject",
      "s3:ListBucket",
    ]
    resources = [
      aws_s3_bucket.this["bronze"].arn,
      "${aws_s3_bucket.this["bronze"].arn}/*",
      aws_s3_bucket.this["silver"].arn,
      "${aws_s3_bucket.this["silver"].arn}/*",
      aws_s3_bucket.this["gold"].arn,
      "${aws_s3_bucket.this["gold"].arn}/*",
      aws_s3_bucket.this["artifacts"].arn,
      "${aws_s3_bucket.this["artifacts"].arn}/*",
    ]
  }

  statement {
    sid = "LandingRead"
    actions = [
      "s3:GetObject",
      "s3:ListBucket",
    ]
    resources = [
      aws_s3_bucket.this["landing"].arn,
      "${aws_s3_bucket.this["landing"].arn}/*",
    ]
  }

  statement {
    sid       = "UseCmk"
    actions   = ["kms:GenerateDataKey", "kms:Decrypt"]
    resources = [aws_kms_key.data.arn]
  }
}

resource "aws_iam_role_policy" "glue" {
  name   = "${local.name_prefix}-glue"
  role   = aws_iam_role.glue.id
  policy = data.aws_iam_policy_document.glue.json
}
