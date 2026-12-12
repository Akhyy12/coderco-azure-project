output "fqdn" {
  value = azurerm_postgresql_flexible_server.main.fqdn
}

output "admin_login" {
  value = azurerm_postgresql_flexible_server.main.administrator_login
}

output "admin_password" {
  value     = random_password.db.result
  sensitive = true
}

output "unleash_db_name" {
  value = azurerm_postgresql_flexible_server_database.unleash.name
}

output "sparet_db_name" {
  value = azurerm_postgresql_flexible_server_database.sparet.name
}
