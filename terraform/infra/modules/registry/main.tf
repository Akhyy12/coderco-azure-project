# Azure Container Registry: where the pipeline pushes the images.
# No admin user: everything logs in with an identity.

resource "azurerm_container_registry" "main" {
  name                = "acrunleashdev"
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "Basic"
  admin_enabled       = false
}
