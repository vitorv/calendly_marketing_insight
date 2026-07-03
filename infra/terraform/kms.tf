# Customer-managed KMS key encrypting all data at rest (FR4 — encryption).
# S3 (landing + bronze + artifacts), SQS DLQ, Secrets Manager, and the
# CloudWatch log groups all use it.

data "aws_iam_policy_document" "kms" {
  # Root retains full control so the key stays manageable via IAM.
  statement {
    sid       = "EnableRootAccount"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
  }

  # CloudWatch Logs must be granted key use via the KEY POLICY (not just IAM)
  # to encrypt log groups with a CMK. Scoped to this project's log groups by
  # ARN pattern to avoid a resource dependency cycle.
  statement {
    sid       = "AllowCloudWatchLogs"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:ReEncrypt*", "kms:GenerateDataKey*", "kms:Describe*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["logs.${data.aws_region.current.name}.amazonaws.com"]
    }
    condition {
      test     = "ArnLike"
      variable = "kms:EncryptionContext:aws:logs:arn"
      values = [
        "arn:aws:logs:${data.aws_region.current.name}:${local.account_id}:log-group:/aws/lambda/${local.name_prefix}-*",
        "arn:aws:logs:${data.aws_region.current.name}:${local.account_id}:log-group:/aws/apigw/${local.name_prefix}-*",
      ]
    }
  }
}

resource "aws_kms_key" "data" {
  description             = "${local.name_prefix} data-at-rest CMK (S3/SQS/Secrets/Logs)"
  deletion_window_in_days = 7
  enable_key_rotation     = true
  policy                  = data.aws_iam_policy_document.kms.json
}

resource "aws_kms_alias" "data" {
  name          = "alias/${local.name_prefix}-data"
  target_key_id = aws_kms_key.data.key_id
}
