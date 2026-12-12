# Everything for the app lives in one resource group. Each part of the
# infrastructure is a module in ./modules, and this file connects them.

resource "azurerm_resource_group" "main" {
  name     = "rg-unleash-app"
  location = var.location
}

module "network" {
  source              = "./modules/network"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

module "database" {
  source              = "./modules/database"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  vnet_id             = module.network.vnet_id
  subnet_id           = module.network.db_subnet_id
}

module "keyvault" {
  source              = "./modules/keyvault"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  db_password         = module.database.admin_password
}

module "registry" {
  source              = "./modules/registry"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

module "identity" {
  source              = "./modules/identity"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  registry_id         = module.registry.id
  key_vault_id        = module.keyvault.id
}

module "monitoring" {
  source              = "./modules/monitoring"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  alert_email         = var.alert_email
  site_url            = "https://${var.subdomain}.${var.domain}/"
  unleash_app_id      = module.container_apps.unleash_id
}

module "container_apps" {
  source              = "./modules/container_apps"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  subnet_id           = module.network.apps_subnet_id
  log_analytics_id    = module.monitoring.log_analytics_id
  identity_id         = module.identity.id
  registry_server     = module.registry.login_server

  db_host         = module.database.fqdn
  db_username     = module.database.admin_login
  unleash_db_name = module.database.unleash_db_name
  sparet_db_name  = module.database.sparet_db_name

  db_password_secret_id   = module.keyvault.db_password_secret_id
  unleash_token_secret_id = module.keyvault.unleash_token_secret_id
  app_password_secret_id  = module.keyvault.app_password_secret_id
  secret_key_secret_id    = module.keyvault.secret_key_secret_id

  app_insights_connection_string = module.monitoring.app_insights_connection_string
  public_url                     = "https://${var.subdomain}.${var.domain}"

  # The identity must be allowed to pull images and read secrets first
  depends_on = [module.identity]
}

module "frontdoor" {
  source                  = "./modules/frontdoor"
  resource_group_name     = azurerm_resource_group.main.name
  origin_host             = module.container_apps.flask_fqdn
  dns_zone_name           = var.domain
  dns_zone_resource_group = var.bootstrap_resource_group
  subdomain               = var.subdomain
}
