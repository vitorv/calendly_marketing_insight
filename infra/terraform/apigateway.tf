# Public HTTPS endpoint for Calendly (FR1). This URL must exist BEFORE an SME
# creates the webhook subscription (context_vault/reference/api_notes.md §1).
# HTTP API (v2) is the cheapest/simplest fit for a single POST route.

resource "aws_apigatewayv2_api" "webhook" {
  name          = "${local.name_prefix}-webhook"
  protocol_type = "HTTP"
  description   = "Calendly invitee.created webhook receiver"
}

resource "aws_apigatewayv2_integration" "receiver" {
  api_id                 = aws_apigatewayv2_api.webhook.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.receiver.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "webhook" {
  api_id    = aws_apigatewayv2_api.webhook.id
  route_key = "POST /webhooks/calendly"
  target    = "integrations/${aws_apigatewayv2_integration.receiver.id}"
}

resource "aws_cloudwatch_log_group" "apigw" {
  name              = "/aws/apigw/${local.name_prefix}-webhook"
  retention_in_days = 30
  kms_key_id        = aws_kms_key.data.arn
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.webhook.id
  name        = "$default"
  auto_deploy = true

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.apigw.arn
    format = jsonencode({
      requestId      = "$context.requestId"
      httpMethod     = "$context.httpMethod"
      routeKey       = "$context.routeKey"
      status         = "$context.status"
      responseLength = "$context.responseLength"
      sourceIp       = "$context.identity.sourceIp"
    })
  }
}

resource "aws_lambda_permission" "apigw" {
  statement_id  = "AllowAPIGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.receiver.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.webhook.execution_arn}/*/*"
}
