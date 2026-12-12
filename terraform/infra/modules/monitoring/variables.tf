variable "resource_group_name" {
  type = string
}

variable "location" {
  type = string
}

variable "alert_email" {
  description = "Where the alert emails are sent"
  type        = string
}

variable "site_url" {
  description = "The URL the availability test visits"
  type        = string
}

variable "unleash_app_id" {
  description = "The Unleash Container App, watched for restarts"
  type        = string
}
