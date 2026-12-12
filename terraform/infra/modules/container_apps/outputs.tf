output "unleash_id" {
  value = azurerm_container_app.unleash.id
}

output "unleash_fqdn" {
  value = azurerm_container_app.unleash.ingress[0].fqdn
}

output "flask_fqdn" {
  value = azurerm_container_app.flask.ingress[0].fqdn
}
