# Key Vault and every secret the apps use. Terraform generates the values,
# and the apps read them through Key Vault references with their managed identity.

data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "main" {
  name                       = "kv-omer-unleash-ne"
  resource_group_name        = var.resource_group_name
  location                   = var.location
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = false
  soft_delete_retention_days = 7
}

# Lets whoever runs Terraform write the secrets below. Terraform runs both from
# my machine and from the pipeline, so it keeps the first principal it was given.
resource "azurerm_role_assignment" "kv_me" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id

  lifecycle {
    ignore_changes = [principal_id]
  }
}

resource "azurerm_key_vault_secret" "db_password" {
  name         = "db-password"
  value        = var.db_password
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]
}

# The token Flask uses to talk to Unleash
resource "random_password" "unleash_token" {
  length  = 32
  special = false
}

resource "azurerm_key_vault_secret" "unleash_backend_token" {
  name         = "unleash-backend-token"
  value        = "default:development.${random_password.unleash_token.result}"
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]
}

# The password I log in to Spåret with
resource "random_password" "sparet_app" {
  length  = 20
  special = false
}

# Signs the login cookie
resource "random_password" "sparet_secret_key" {
  length  = 64
  special = false
}

resource "azurerm_key_vault_secret" "sparet_app_password" {
  name         = "sparet-app-password"
  value        = random_password.sparet_app.result
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]

  # I can set my own password in Key Vault without the next apply overwriting it
  lifecycle {
    ignore_changes = [value]
  }
}

resource "azurerm_key_vault_secret" "sparet_secret_key" {
  name         = "sparet-secret-key"
  value        = random_password.sparet_secret_key.result
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]
}
