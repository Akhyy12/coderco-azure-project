output "dns_name_servers" {
  value = azurerm_dns_zone.main.name_servers
}