# Dead-letter queue for webhook deliveries the receiver could not land.
# The Lambda pushes the raw event here on failure so it can be replayed
# (FR4 — failure-reload / the webhook path's part of it).

resource "aws_sqs_queue" "webhook_dlq" {
  name                       = "${local.name_prefix}-webhook-dlq"
  message_retention_seconds  = 1209600 # 14 days
  visibility_timeout_seconds = 60
  kms_master_key_id          = aws_kms_key.data.id
}
