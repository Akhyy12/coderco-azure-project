variable "resource_group_name" {
  type = string
}

variable "location" {
  type = string
}

variable "subnet_id" {
  type = string
}

variable "log_analytics_id" {
  type = string
}

variable "identity_id" {
  description = "The managed identity both apps run as"
  type        = string
}

variable "registry_server" {
  description = "Login server of the container registry, e.g. acrunleashdev.azurecr.io"
  type        = string
}

variable "db_host" {
  type = string
}

variable "db_username" {
  type = string
}

variable "unleash_db_name" {
  type = string
}

variable "sparet_db_name" {
  type = string
}

variable "db_password_secret_id" {
  type = string
}

variable "unleash_token_secret_id" {
  type = string
}

variable "app_password_secret_id" {
  type = string
}

variable "secret_key_secret_id" {
  type = string
}

variable "app_insights_connection_string" {
  type      = string
  sensitive = true
}

variable "public_url" {
  description = "The public address of the app, e.g. https://tm.omertiftikci.com"
  type        = string
}
