# Key Vault and every secret the apps use. Terraform generates the values,
# the apps read them through Key Vault references with their managed identity.

data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "main" {
  name                       = "kv-omer-unleash-ne"
  resource_group_name        = azurerm_resource_group.main.name
  location                   = azurerm_resource_group.main.location
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  purge_protection_enabled   = false
  soft_delete_retention_days = 7
}

resource "azurerm_role_assignment" "kv_me" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_key_vault_secret" "db_password" {
  name         = "db-password"
  value        = random_password.db.result
  key_vault_id = azurerm_key_vault.main.id

  depends_on = [azurerm_role_assignment.kv_me]
}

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

# The password you log in to Spåret with. Read it with:
# az keyvault secret show --vault-name kv-omer-unleash-ne -n sparet-app-password --query value -o tsv
resource "random_password" "sparet_app" {
  length  = 20
  special = false
}

# Signs the login cookie. Changing it logs everyone out.
resource "random_password" "sparet_secret_key" {
  length  = 64
  special = false
}

resource "azurerm_key_vault_secret" "sparet_app_password" {
  name         = "sparet-app-password"
  value        = random_password.sparet_app.result
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]

  # Terraform creates a first password, but I can change it myself in Key Vault
  # without the next apply overwriting it.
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
