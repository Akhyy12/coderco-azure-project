# The resource group that holds everything for the app.
# The rest of the infrastructure is split by area: network.tf, database.tf,
# keyvault.tf, identity.tf, registry.tf, container_apps.tf, frontdoor.tf
# and monitoring.tf. Terraform reads every .tf file in this folder as one.

resource "azurerm_resource_group" "main" {
  name     = "rg-unleash-app"
  location = "northeurope"
}
