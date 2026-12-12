output "id" {
  value = azurerm_key_vault.main.id
}

output "db_password_secret_id" {
  value = azurerm_key_vault_secret.db_password.versionless_id
}

output "unleash_token_secret_id" {
  value = azurerm_key_vault_secret.unleash_backend_token.versionless_id
}

output "app_password_secret_id" {
  value = azurerm_key_vault_secret.sparet_app_password.versionless_id
}

output "secret_key_secret_id" {
  value = azurerm_key_vault_secret.sparet_secret_key.versionless_id
}
