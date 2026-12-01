output "unleash_url" {
  value = "https://${azurerm_container_app.unleash.ingress[0].fqdn}"
}

output "flask_url" {
  value = "https://${azurerm_container_app.flask.ingress[0].fqdn}"
}

output "tm_url" {
  value = "https://tm.omertiftikci.com"
}