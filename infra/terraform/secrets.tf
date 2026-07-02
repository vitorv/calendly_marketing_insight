# Secrets Manager holds the Calendly webhook signing key used by the receiver
# Lambda to verify HMAC signatures. The secret VALUE is NEVER set from Terraform
# (it must not live in state or the repo). After apply, set it out-of-band:
#
#   aws secretsmanager put-secret-value \
#     --secret-id <this ARN> \
#     --secret-string '{"signing_key":"<from Calendly subscription>"}'
#
# The signing key is returned when the SME creates the webhook subscription
# against the receiver URL (see context_vault/reference/api_notes.md §1).

resource "aws_secretsmanager_secret" "calendly_signing_key" {
  name        = "${local.name_prefix}/calendly/webhook-signing-key"
  description = "Calendly webhook signing key (HMAC) for the receiver Lambda."
  kms_key_id  = aws_kms_key.data.arn
}
