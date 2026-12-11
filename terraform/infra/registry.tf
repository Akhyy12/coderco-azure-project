# Azure Container Registry: where the pipeline pushes the images.

resource "azurerm_container_registry" "main" {
  name                = "acrunleashdev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "Basic"
  admin_enabled       = false
}
