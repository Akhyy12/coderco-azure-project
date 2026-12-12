variable "location" {
  type    = string
  default = "northeurope"
}

variable "domain" {
  description = "The domain whose DNS zone was created in bootstrap"
  type        = string
  default     = "omertiftikci.com"
}

variable "subdomain" {
  description = "The app is served at <subdomain>.<domain>"
  type        = string
  default     = "tm"
}

variable "bootstrap_resource_group" {
  description = "The resource group created by bootstrap (state, DNS zone, GitHub identity)"
  type        = string
  default     = "rg-unleash-terraform"
}

variable "alert_email" {
  description = "Email address that receives the monitoring alerts"
  type        = string
  default     = "alerts@example.com"
}
