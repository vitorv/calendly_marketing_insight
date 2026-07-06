# ---------------------------------------------------------------------------
# Orchestration & scheduling (Phase 6, FR4): EventBridge Scheduler -> Step
# Functions state machine wrapping the 4 Glue jobs, with per-task Retry
# (failure-reload) and Catch -> SNS failure alerts. This replaces the manual
# `aws glue start-job-run` chain from Phases 3-5.
#
# One state machine handles both cadences via an input flag `run_spend`:
#   * spend-daily      schedule -> {"run_spend": true}  (spend + invitees + silver + gold)
#   * bookings-frequent schedule -> {"run_spend": false} (invitees + silver + gold)
# Silver/Gold are full recomputes from Bronze, so every run yields consistent Gold.
# ---------------------------------------------------------------------------

# --- SNS failure-alert topic -------------------------------------------------

resource "aws_sns_topic" "pipeline_alerts" {
  name              = "${local.name_prefix}-pipeline-alerts"
  kms_master_key_id = "alias/aws/sns" # AWS-managed key; no CMK policy edit needed
}

resource "aws_sns_topic_subscription" "pipeline_alerts_email" {
  count     = var.alert_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.pipeline_alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# --- Step Functions state machine -------------------------------------------

resource "aws_cloudwatch_log_group" "sfn" {
  # vendedlogs path keeps Step Functions' auto-managed resource policy small.
  name              = "/aws/vendedlogs/states/${local.name_prefix}-medallion"
  retention_in_days = 14
}

locals {
  # Shared retry policy = the "failure-reload"/retry mechanism (FR4). Also rides
  # out Glue ConcurrentRunsExceededException if a run overlaps (jobs are max 1
  # concurrent run).
  sfn_retry = {
    ErrorEquals     = ["States.ALL"]
    IntervalSeconds = 30
    MaxAttempts     = 2
    BackoffRate     = 2.0
  }
  sfn_catch = [{
    ErrorEquals = ["States.ALL"]
    ResultPath  = "$.error"
    Next        = "NotifyFailure"
  }]

  medallion_definition = jsonencode({
    Comment = "Calendly medallion pipeline: (spend?) -> invitees bronze -> silver -> gold"
    StartAt = "RunSpendChoice"
    States = {
      RunSpendChoice = {
        Type = "Choice"
        Choices = [{
          Variable      = "$.run_spend"
          BooleanEquals = true
          Next          = "SpendIngest"
        }]
        Default = "InviteesBronze"
      }
      SpendIngest = {
        Type       = "Task"
        Resource   = "arn:aws:states:::glue:startJobRun.sync"
        Parameters = { JobName = aws_glue_job.spend_ingest.name }
        Retry      = [local.sfn_retry]
        Catch      = local.sfn_catch
        ResultPath = "$.spend"
        Next       = "InviteesBronze"
      }
      InviteesBronze = {
        Type       = "Task"
        Resource   = "arn:aws:states:::glue:startJobRun.sync"
        Parameters = { JobName = aws_glue_job.invitees_bronze.name }
        Retry      = [local.sfn_retry]
        Catch      = local.sfn_catch
        ResultPath = "$.invitees"
        Next       = "BronzeToSilver"
      }
      BronzeToSilver = {
        Type       = "Task"
        Resource   = "arn:aws:states:::glue:startJobRun.sync"
        Parameters = { JobName = aws_glue_job.bronze_to_silver.name }
        Retry      = [local.sfn_retry]
        Catch      = local.sfn_catch
        ResultPath = "$.silver"
        Next       = "SilverToGold"
      }
      SilverToGold = {
        Type       = "Task"
        Resource   = "arn:aws:states:::glue:startJobRun.sync"
        Parameters = { JobName = aws_glue_job.silver_to_gold.name }
        Retry      = [local.sfn_retry]
        Catch      = local.sfn_catch
        ResultPath = "$.gold"
        Next       = "Succeed"
      }
      NotifyFailure = {
        Type     = "Task"
        Resource = "arn:aws:states:::sns:publish"
        Parameters = {
          TopicArn    = aws_sns_topic.pipeline_alerts.arn
          Subject     = "Calendly medallion pipeline FAILED"
          "Message.$" = "States.Format('Calendly medallion pipeline execution {} failed. Cause: {}', $$.Execution.Name, $.error.Cause)"
        }
        Next = "FailState"
      }
      FailState = {
        Type  = "Fail"
        Error = "MedallionPipelineFailed"
        Cause = "A Glue job in the medallion pipeline failed after retries."
      }
      Succeed = { Type = "Succeed" }
    }
  })
}

resource "aws_sfn_state_machine" "medallion" {
  name     = "${local.name_prefix}-medallion-pipeline"
  role_arn = aws_iam_role.sfn.arn
  type     = "STANDARD"

  definition = local.medallion_definition

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.sfn.arn}:*"
    include_execution_data = true
    level                  = "ERROR"
  }
}

# --- Step Functions execution role ------------------------------------------

data "aws_iam_policy_document" "sfn_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "sfn" {
  name               = "${local.name_prefix}-sfn"
  assume_role_policy = data.aws_iam_policy_document.sfn_assume.json
}

data "aws_iam_policy_document" "sfn" {
  statement {
    sid     = "RunGlueJobs"
    actions = ["glue:StartJobRun", "glue:GetJobRun", "glue:GetJobRuns", "glue:BatchStopJobRun"]
    resources = [
      aws_glue_job.spend_ingest.arn,
      aws_glue_job.invitees_bronze.arn,
      aws_glue_job.bronze_to_silver.arn,
      aws_glue_job.silver_to_gold.arn,
    ]
  }

  statement {
    sid       = "PublishAlerts"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.pipeline_alerts.arn]
  }

  # CloudWatch Logs delivery for the state machine's logging_configuration.
  statement {
    sid = "LogsDelivery"
    actions = [
      "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies", "logs:DescribeLogGroups",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "sfn" {
  name   = "${local.name_prefix}-sfn"
  role   = aws_iam_role.sfn.id
  policy = data.aws_iam_policy_document.sfn.json
}

# --- EventBridge Scheduler --------------------------------------------------

data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name_prefix}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

data "aws_iam_policy_document" "scheduler" {
  statement {
    sid       = "StartPipeline"
    actions   = ["states:StartExecution"]
    resources = [aws_sfn_state_machine.medallion.arn]
  }
}

resource "aws_iam_role_policy" "scheduler" {
  name   = "${local.name_prefix}-scheduler"
  role   = aws_iam_role.scheduler.id
  policy = data.aws_iam_policy_document.scheduler.json
}

# Daily: full pipeline incl. spend ingest (cheap ~1 run/day).
resource "aws_scheduler_schedule" "spend_daily" {
  name  = "${local.name_prefix}-spend-daily"
  state = var.spend_schedule_state

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression          = var.spend_schedule_cron
  schedule_expression_timezone = "UTC"

  target {
    arn      = aws_sfn_state_machine.medallion.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ run_spend = true })
  }
}

# Frequent: bookings-only refresh. DISABLED by default (cost — see variables.tf).
resource "aws_scheduler_schedule" "bookings_frequent" {
  name  = "${local.name_prefix}-bookings-frequent"
  state = var.bookings_schedule_state

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression = var.bookings_schedule_rate

  target {
    arn      = aws_sfn_state_machine.medallion.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ run_spend = false })
  }
}
