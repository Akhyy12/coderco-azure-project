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

# DNS-zon för domänen. Ligger i bootstrap så att den aldrig rivs,
# och namnservrarna hos Namecheap aldrig behöver ändras igen.
resource "azurerm_dns_zone" "main" {
  name                = "omertiftikci.com"
  resource_group_name = azurerm_resource_group.main.name
}

# Identitet som GitHub Actions loggar in som (OIDC, inga lösenord).
# Ligger i bootstrap så att client_id aldrig ändras när infra rivs.
resource "azurerm_user_assigned_identity" "github" {
  name                = "id-github-actions"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

# Azure litar BARA på main-branchen i just ditt repo
resource "azurerm_federated_identity_credential" "github_main" {
  name                = "github-main"
  resource_group_name = azurerm_resource_group.main.name
  parent_id           = azurerm_user_assigned_identity.github.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://token.actions.githubusercontent.com"
  subject             = "repo:Akhyy12@232551973/coderco-azure-project@1455476705:ref:refs/heads/main"
}