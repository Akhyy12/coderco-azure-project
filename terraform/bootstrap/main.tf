resource "azurerm_resource_group" "main" {
  name     = "rg-unleash-terraform"
  location = "swedencentral"
}

resource "azurerm_storage_account" "main" {
  name                            = "omerunleashtfstate"
  resource_group_name             = azurerm_resource_group.main.name
  location                        = azurerm_resource_group.main.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false

  blob_properties {
    versioning_enabled = true
  }
}

resource "azurerm_storage_container" "tfstate" {
  name                  = "tfstate"
  storage_account_id    = azurerm_storage_account.main.id
  container_access_type = "private"
}

# DNS zone for the domain. It lives in bootstrap so it is never destroyed
# and the name servers at Namecheap never need changing again.
resource "azurerm_dns_zone" "main" {
  name                = "omertiftikci.com"
  resource_group_name = azurerm_resource_group.main.name
}

# Identity that GitHub Actions logs in as (OIDC, no passwords).
# It lives in bootstrap so client_id never changes when infra is destroyed.
resource "azurerm_user_assigned_identity" "github" {
  name                = "id-github-actions"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

# Azure ONLY trusts the main branch of this exact repo
resource "azurerm_federated_identity_credential" "github_main" {
  name                = "github-main"
  resource_group_name = azurerm_resource_group.main.name
  parent_id           = azurerm_user_assigned_identity.github.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://token.actions.githubusercontent.com"
  subject             = "repo:Akhyy12@232551973/coderco-azure-project@1455476705:ref:refs/heads/main"
}