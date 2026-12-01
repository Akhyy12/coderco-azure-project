output "dns_name_servers" {
  value = azurerm_dns_zone.main.name_servers
}

output "github_client_id" {
  value = azurerm_user_assigned_identity.github.client_id
}