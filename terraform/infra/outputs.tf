output "app_url" {
  value = module.frontdoor.url
}

output "flask_url" {
  value = "https://${module.container_apps.flask_fqdn}"
}

output "unleash_url" {
  value = "https://${module.container_apps.unleash_fqdn}"
}
