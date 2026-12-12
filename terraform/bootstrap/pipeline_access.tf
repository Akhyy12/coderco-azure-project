# What the GitHub Actions identity may do. These roles live in bootstrap, not
# infra, so the destroy pipeline can't remove its own rights halfway through.

data "azurerm_subscription" "current" {}

# Create, change and delete resources, read the Terraform state and write DNS records
resource "azurerm_role_assignment" "github_contributor" {
  scope                = data.azurerm_subscription.current.id
  role_definition_name = "Contributor"
  principal_id         = azurerm_user_assigned_identity.github.principal_id
}

# Give the apps' identity its roles (AcrPull, Key Vault Secrets User)
resource "azurerm_role_assignment" "github_rbac_admin" {
  scope                = data.azurerm_subscription.current.id
  role_definition_name = "Role Based Access Control Administrator"
  principal_id         = azurerm_user_assigned_identity.github.principal_id
}

# Write the secrets in Key Vault
resource "azurerm_role_assignment" "github_kv_secrets" {
  scope                = data.azurerm_subscription.current.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = azurerm_user_assigned_identity.github.principal_id
}

# The Terraform plan pipeline also runs on pull requests, which GitHub signs
# with a different subject than pushes to main
resource "azurerm_federated_identity_credential" "github_pull_request" {
  name                = "github-pull-request"
  resource_group_name = azurerm_resource_group.main.name
  parent_id           = azurerm_user_assigned_identity.github.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://token.actions.githubusercontent.com"
  subject             = "repo:Akhyy12@232551973/coderco-azure-project@1455476705:pull_request"
}
