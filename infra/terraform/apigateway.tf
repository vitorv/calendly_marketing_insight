# Public HTTPS endpoint for Calendly (FR1).
#
# ⚠️ The HTTP API is CONSOLE-MANAGED, not Terraform-managed (known-issue #7).
# During the 2026-07-10 SME meeting the original Terraform-managed API was deleted
# and a new one was hand-created in the console, then repointed in Calendly:
#     API id  : mh1ew9i7a3   (name "Calendly webhook")
#     route   : POST /calendly-vitor
#     trigger : calendly-mktg-dev-webhook-receiver Lambda (permission added by the console)
# The Calendly subscription now delivers to that URL. To avoid Terraform recreating a
# duplicate API (and to avoid any apply repointing/breaking the live endpoint), the 5
# former resources (api / integration / route / stage / lambda_permission) were removed
# from state on 2026-07-10 and their config deleted here.
#
# If you later want the API back under Terraform: recreate the resource blocks to match
# the console API exactly (name, `route_key = "POST /calendly-vitor"`, integration, stage,
# lambda permission) and `terraform import` each — but note that re-adopting risks an apply
# mutating the live endpoint the SME's Calendly subscription depends on.

# Access-log group retained (still exists in AWS; the SME deleted only the API). It is
# currently orphaned — the console API is not wired to it — but kept as a managed resource
# so no apply destroys it. Safe to delete manually if you don't want console-API logging here.
resource "aws_cloudwatch_log_group" "apigw" {
  name              = "/aws/apigw/${local.name_prefix}-webhook"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.data.arn
}
