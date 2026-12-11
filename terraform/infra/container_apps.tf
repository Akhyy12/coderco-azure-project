# The Container Apps environment and the two apps: Unleash and Spåret (Flask).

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

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # The pipeline owns the image tag, Terraform owns everything else
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [
    azurerm_role_assignment.acr_pull,
    azurerm_role_assignment.kv_apps,
  ]
}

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
    # Always at least one running: no cold start when someone (e.g. a recruiter) opens the site.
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

      # Database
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

      # Login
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

      # Is the process alive? (does not touch the database, so a paused database does not restart the app)
      liveness_probe {
        transport = "HTTP"
        port      = 3000
        path      = "/static/theme.js"
      }
      # Ready for traffic? (also checks the database)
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

    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # The pipeline owns the image tag, Terraform owns everything else
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }

  depends_on = [
    azurerm_role_assignment.acr_pull,
    azurerm_role_assignment.kv_apps,
  ]
}
