# Identities and permissions (least privilege).
# The apps' identity may only pull images and read secrets.
# The GitHub Actions identity (created in bootstrap) may push images and deploy.

resource "azurerm_user_assigned_identity" "apps" {
  name                = "id-unleash-apps"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

resource "azurerm_role_assignment" "acr_pull" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.apps.principal_id
}

resource "azurerm_role_assignment" "kv_apps" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.apps.principal_id
}

data "azurerm_user_assigned_identity" "github" {
  name                = "id-github-actions"
  resource_group_name = "rg-unleash-terraform"
}

resource "azurerm_role_assignment" "github_acr_push" {
  scope                = azurerm_container_registry.main.id
  role_definition_name = "AcrPush"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
}

resource "azurerm_role_assignment" "github_deploy" {
  scope                = azurerm_resource_group.main.id
  role_definition_name = "Contributor"
  principal_id         = data.azurerm_user_assigned_identity.github.principal_id
}
