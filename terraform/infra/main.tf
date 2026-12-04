resource "azurerm_resource_group" "main" {
  name     = "rg-unleash-app"
  location = "northeurope"
}

resource "azurerm_virtual_network" "main" {
  name                = "vnet-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  address_space       = ["10.0.0.0/16"]
}

resource "azurerm_subnet" "apps" {
  name                 = "snet-apps"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.0.0.0/23"]

  delegation {
    name = "containerapps"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet" "db" {
  name                 = "snet-db"
  resource_group_name  = azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = ["10.0.2.0/24"]

  delegation {
    name = "postgres"
    service_delegation {
      name    = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

# ---------- 4b: PostgreSQL ----------

resource "random_password" "db" {
  length           = 24
  special          = true
  override_special = "!#%*-_=+"
}

resource "azurerm_private_dns_zone" "postgres" {
  name                = "unleash.postgres.database.azure.com"
  resource_group_name = azurerm_resource_group.main.name
}

resource "azurerm_private_dns_zone_virtual_network_link" "postgres" {
  name                  = "postgres-vnet-link"
  private_dns_zone_name = azurerm_private_dns_zone.postgres.name
  virtual_network_id    = azurerm_virtual_network.main.id
  resource_group_name   = azurerm_resource_group.main.name
}

resource "azurerm_postgresql_flexible_server" "main" {
  name                          = "psql-omer-unleash-ne"
  resource_group_name           = azurerm_resource_group.main.name
  location                      = azurerm_resource_group.main.location
  version                       = "16"
  delegated_subnet_id           = azurerm_subnet.db.id
  private_dns_zone_id           = azurerm_private_dns_zone.postgres.id
  public_network_access_enabled = false

  administrator_login    = "unleashadmin"
  administrator_password = random_password.db.result

  sku_name              = "B_Standard_B1ms"
  storage_mb            = 32768
  backup_retention_days = 7

  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]

  lifecycle {
    ignore_changes = [zone]
  }
}

resource "azurerm_postgresql_flexible_server_database" "unleash" {
  name      = "unleash"
  server_id = azurerm_postgresql_flexible_server.main.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# Spåret: egen databas på samma server som Unleash (ingen extra kostnad)
resource "azurerm_postgresql_flexible_server_database" "sparet" {
  name      = "jobtracker"
  server_id = azurerm_postgresql_flexible_server.main.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

# ---------- 4c: Key Vault ----------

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

# ---------- 5a: Container Registry ----------

resource "azurerm_container_registry" "main" {
  name                = "acrunleashdev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "Basic"
  admin_enabled       = false
}

# ---------- 5c: Identitet och behörigheter ----------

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

# ---------- 5d: Container Apps Environment ----------

resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

resource "azurerm_container_app_environment" "main" {
  name                       = "cae-unleash-dev"
  resource_group_name        = azurerm_resource_group.main.name
  location                   = azurerm_resource_group.main.location
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
  infrastructure_subnet_id   = azurerm_subnet.apps.id

  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

# ---------- 5e: Unleash ----------

resource "random_password" "unleash_admin" {
  length  = 24
  special = false
}

resource "random_password" "unleash_token" {
  length  = 32
  special = false
}

resource "azurerm_key_vault_secret" "unleash_admin_password" {
  name         = "unleash-admin-password"
  value        = random_password.unleash_admin.result
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]
}

resource "azurerm_key_vault_secret" "unleash_backend_token" {
  name         = "unleash-backend-token"
  value        = "default:development.${random_password.unleash_token.result}"
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]
}

# ---------- Spåret: hemligheter ----------

# Lösenordet du loggar in med. Läs det med:
# az keyvault secret show --vault-name kv-omer-unleash-ne -n sparet-app-password --query value -o tsv
resource "random_password" "sparet_app" {
  length  = 20
  special = false
}

# Signerar inloggnings-cookien. Byts den loggas alla ut.
resource "random_password" "sparet_secret_key" {
  length  = 64
  special = false
}

resource "azurerm_key_vault_secret" "sparet_app_password" {
  name         = "sparet-app-password"
  value        = random_password.sparet_app.result
  key_vault_id = azurerm_key_vault.main.id
  depends_on   = [azurerm_role_assignment.kv_me]

  # Terraform skapar ett startlösenord, men jag kan byta det själv i Key Vault
  # utan att nästa apply skriver över det.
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

resource "azurerm_container_app" "unleash" {
  name                         = "ca-unleash"
  resource_group_name          = azurerm_resource_group.main.name
  container_app_environment_id = azurerm_container_app_environment.main.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.apps.id]
  }

  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.apps.id
  }

  secret {
    name                = "db-password"
    key_vault_secret_id = azurerm_key_vault_secret.db_password.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }
  secret {
    name                = "admin-password"
    key_vault_secret_id = azurerm_key_vault_secret.unleash_admin_password.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }
  secret {
    name                = "backend-token"
    key_vault_secret_id = azurerm_key_vault_secret.unleash_backend_token.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }

  template {
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "unleash"
      image  = "${azurerm_container_registry.main.login_server}/unleash:v1"
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "DATABASE_HOST"
        value = azurerm_postgresql_flexible_server.main.fqdn
      }
      env {
        name  = "DATABASE_NAME"
        value = azurerm_postgresql_flexible_server_database.unleash.name
      }
      env {
        name  = "DATABASE_USERNAME"
        value = azurerm_postgresql_flexible_server.main.administrator_login
      }
      env {
        name        = "DATABASE_PASSWORD"
        secret_name = "db-password"
      }
      env {
        name  = "DATABASE_SSL"
        value = "true"
      }
      env {
        name        = "UNLEASH_DEFAULT_ADMIN_PASSWORD"
        secret_name = "admin-password"
      }
      env {
        name        = "INIT_BACKEND_API_TOKENS"
        secret_name = "backend-token"
      }

      liveness_probe {
        transport     = "HTTP"
        port          = 4242
        path          = "/health"
        initial_delay = 30
      }
      readiness_probe {
        transport = "HTTP"
        port      = 4242
        path      = "/health"
      }
    }
  }

  ingress {
    external_enabled           = true
    target_port                = 4242
    allow_insecure_connections = false

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # NYTT: pipelinen äger image-taggen, Terraform äger resten
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [
    azurerm_role_assignment.acr_pull,
    azurerm_role_assignment.kv_apps,
  ]
}

# ---------- 5f: Flask ----------

resource "azurerm_container_app" "flask" {
  name                         = "ca-flask"
  resource_group_name          = azurerm_resource_group.main.name
  container_app_environment_id = azurerm_container_app_environment.main.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.apps.id]
  }

  registry {
    server   = azurerm_container_registry.main.login_server
    identity = azurerm_user_assigned_identity.apps.id
  }

  secret {
    name                = "unleash-token"
    key_vault_secret_id = azurerm_key_vault_secret.unleash_backend_token.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }
  secret {
    name                = "db-password"
    key_vault_secret_id = azurerm_key_vault_secret.db_password.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }
  secret {
    name                = "app-password"
    key_vault_secret_id = azurerm_key_vault_secret.sparet_app_password.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }
  secret {
    name                = "secret-key"
    key_vault_secret_id = azurerm_key_vault_secret.sparet_secret_key.versionless_id
    identity            = azurerm_user_assigned_identity.apps.id
  }
  secret {
    name  = "appinsights"
    value = azurerm_application_insights.main.connection_string
  }

  template {
    # Alltid minst en igång: ingen kallstart när någon (t.ex. en rekryterare) öppnar sajten.
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "flask"
      image  = "${azurerm_container_registry.main.login_server}/flask:v1"
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "UNLEASH_URL"
        value = "https://${azurerm_container_app.unleash.ingress[0].fqdn}/api"
      }
      env {
        name        = "UNLEASH_API_TOKEN"
        secret_name = "unleash-token"
      }

      # Databasen
      env {
        name  = "DATABASE_HOST"
        value = azurerm_postgresql_flexible_server.main.fqdn
      }
      env {
        name  = "DATABASE_NAME"
        value = azurerm_postgresql_flexible_server_database.sparet.name
      }
      env {
        name  = "DATABASE_USERNAME"
        value = azurerm_postgresql_flexible_server.main.administrator_login
      }
      env {
        name        = "DATABASE_PASSWORD"
        secret_name = "db-password"
      }
      env {
        name  = "DATABASE_SSL"
        value = "true"
      }

      # Inloggning
      env {
        name        = "APP_PASSWORD"
        secret_name = "app-password"
      }
      env {
        name        = "SECRET_KEY"
        secret_name = "secret-key"
      }
      env {
        name  = "PUBLIC_URL"
        value = "https://tm.omertiftikci.com"
      }

      # Observability
      env {
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights"
      }

      # Lever processen? (rör inte databasen, så en pausad databas startar inte om appen)
      liveness_probe {
        transport = "HTTP"
        port      = 3000
        path      = "/static/theme.js"
      }
      # Redo för trafik? (kollar även databasen)
      readiness_probe {
        transport = "HTTP"
        port      = 3000
        path      = "/health"
      }
    }
  }

  ingress {
    external_enabled           = true
    target_port                = 3000
    allow_insecure_connections = false

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # NYTT: pipelinen äger image-taggen, Terraform äger resten
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [
    azurerm_role_assignment.acr_pull,
    azurerm_role_assignment.kv_apps,
  ]
}

# ---------- 6b: Front Door ----------

data "azurerm_dns_zone" "main" {
  name                = "omertiftikci.com"
  resource_group_name = "rg-unleash-terraform"
}

resource "azurerm_cdn_frontdoor_profile" "main" {
  name                = "afd-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  sku_name            = "Standard_AzureFrontDoor"
}

resource "azurerm_cdn_frontdoor_endpoint" "main" {
  name                     = "tm-omertiftikci"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.main.id
}

resource "azurerm_cdn_frontdoor_origin_group" "flask" {
  name                     = "og-flask"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.main.id

  load_balancing {
    sample_size                 = 4
    successful_samples_required = 3
  }

  health_probe {
    path                = "/"
    protocol            = "Https"
    request_type        = "GET"
    interval_in_seconds = 100
  }
}

resource "azurerm_cdn_frontdoor_origin" "flask" {
  name                           = "origin-flask"
  cdn_frontdoor_origin_group_id  = azurerm_cdn_frontdoor_origin_group.flask.id
  enabled                        = true
  host_name                      = azurerm_container_app.flask.ingress[0].fqdn
  origin_host_header             = azurerm_container_app.flask.ingress[0].fqdn
  http_port                      = 80
  https_port                     = 443
  certificate_name_check_enabled = true
  priority                       = 1
  weight                         = 1000
}

resource "azurerm_cdn_frontdoor_custom_domain" "tm" {
  name                     = "tm-omertiftikci-com"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.main.id
  dns_zone_id              = data.azurerm_dns_zone.main.id
  host_name                = "tm.omertiftikci.com"

  tls {
    certificate_type = "ManagedCertificate"
    minimum_version  = "TLS12"
  }
}

resource "azurerm_dns_txt_record" "tm_validation" {
  name                = "_dnsauth.tm"
  zone_name           = data.azurerm_dns_zone.main.name
  resource_group_name = data.azurerm_dns_zone.main.resource_group_name
  ttl                 = 3600

  record {
    value = azurerm_cdn_frontdoor_custom_domain.tm.validation_token
  }
}

resource "azurerm_cdn_frontdoor_route" "flask" {
  name                            = "route-flask"
  cdn_frontdoor_endpoint_id       = azurerm_cdn_frontdoor_endpoint.main.id
  cdn_frontdoor_origin_group_id   = azurerm_cdn_frontdoor_origin_group.flask.id
  cdn_frontdoor_origin_ids        = [azurerm_cdn_frontdoor_origin.flask.id]
  cdn_frontdoor_custom_domain_ids = [azurerm_cdn_frontdoor_custom_domain.tm.id]
  supported_protocols             = ["Http", "Https"]
  patterns_to_match               = ["/*"]
  forwarding_protocol             = "HttpsOnly"
  https_redirect_enabled          = true
  link_to_default_domain          = true
}

resource "azurerm_cdn_frontdoor_custom_domain_association" "tm" {
  cdn_frontdoor_custom_domain_id = azurerm_cdn_frontdoor_custom_domain.tm.id
  cdn_frontdoor_route_ids        = [azurerm_cdn_frontdoor_route.flask.id]
}

resource "azurerm_dns_cname_record" "tm" {
  name                = "tm"
  zone_name           = data.azurerm_dns_zone.main.name
  resource_group_name = data.azurerm_dns_zone.main.resource_group_name
  ttl                 = 3600
  record              = azurerm_cdn_frontdoor_endpoint.main.host_name

  depends_on = [
    azurerm_cdn_frontdoor_route.flask,
    azurerm_cdn_frontdoor_custom_domain_association.tm,
  ]
}

# ---------- 7: NYTT, behörigheter för GitHub Actions ----------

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

# ---------- 8: Övervakning och larm ----------

# Vem som larmas, och hur
resource "azurerm_monitor_action_group" "main" {
  name                = "ag-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "unleashdev"

  email_receiver {
    name          = "omer"
    email_address = var.alert_email
  }
}

# Application Insights: samlar resultaten från tillgänglighetstestet
resource "azurerm_application_insights" "main" {
  name                = "appi-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  workspace_id        = azurerm_log_analytics_workspace.main.id
  application_type    = "web"
}

# Besöker sajten utifrån, från tre platser i Europa
resource "azurerm_application_insights_standard_web_test" "tm" {
  name                    = "webtest-tm-omertiftikci"
  resource_group_name     = azurerm_resource_group.main.name
  location                = azurerm_resource_group.main.location
  application_insights_id = azurerm_application_insights.main.id
  geo_locations           = ["emea-nl-ams-azr", "emea-gb-db3-azr", "emea-fr-pra-edge"]
  frequency               = 900 # var 15:e minut
  timeout                 = 30
  enabled                 = true

  request {
    url = "https://tm.omertiftikci.com/"
  }

  validation_rules {
    expected_status_code        = 200
    ssl_check_enabled           = true
    ssl_cert_remaining_lifetime = 7 # larma om certifikatet går ut inom 7 dagar
  }

  # Azure lägger till en egen tagg automatiskt, ignorera den
  lifecycle {
    ignore_changes = [tags]
  }
}

# Larm 1: sajten svarar inte från minst 2 av 3 platser
resource "azurerm_monitor_metric_alert" "site_down" {
  name                = "alert-tm-site-down"
  resource_group_name = azurerm_resource_group.main.name
  scopes = [
    azurerm_application_insights_standard_web_test.tm.id,
    azurerm_application_insights.main.id,
  ]
  description = "https://tm.omertiftikci.com svarar inte"
  severity    = 1

  application_insights_web_test_location_availability_criteria {
    web_test_id           = azurerm_application_insights_standard_web_test.tm.id
    component_id          = azurerm_application_insights.main.id
    failed_location_count = 2
  }

  action {
    action_group_id = azurerm_monitor_action_group.main.id
  }
}

# Larm 2: Unleash-containern har startats om
resource "azurerm_monitor_metric_alert" "unleash_restarts" {
  name                = "alert-unleash-restarts"
  resource_group_name = azurerm_resource_group.main.name
  scopes              = [azurerm_container_app.unleash.id]
  description         = "Unleash har startats om, kolla loggarna"
  severity            = 2
  frequency           = "PT5M"
  window_size         = "PT15M"

  criteria {
    metric_namespace = "Microsoft.App/containerApps"
    metric_name      = "RestartCount"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = 0
  }

  action {
    action_group_id = azurerm_monitor_action_group.main.id
  }
}
