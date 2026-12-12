variable "resource_group_name" {
  type = string
}

variable "origin_host" {
  description = "The Flask app's own address in Container Apps"
  type        = string
}

variable "dns_zone_name" {
  description = "The domain, e.g. omertiftikci.com"
  type        = string
}

variable "dns_zone_resource_group" {
  description = "The resource group the DNS zone is in (created by bootstrap)"
  type        = string
}

variable "subdomain" {
  type    = string
  default = "tm"
}
