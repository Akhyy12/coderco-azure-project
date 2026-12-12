# The Container Apps environment and the two apps: Unleash and Spåret (Flask).
# Both apps run as the same managed identity, which pulls images from the
# registry and reads secrets from Key Vault. No passwords are stored here.

resource "azurerm_container_app_environment" "main" {
  name                       = "cae-unleash-dev"
  resource_group_name        = var.resource_group_name
  location                   = var.location
  log_analytics_workspace_id = var.log_analytics_id
  infrastructure_subnet_id   = var.subnet_id

  workload_profile {
    name                  = "Consumption"
    workload_profile_type = "Consumption"
  }
}

resource "azurerm_container_app" "unleash" {
  name                         = "ca-unleash"
  resource_group_name          = var.resource_group_name
  container_app_environment_id = azurerm_container_app_environment.main.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"

  identity {
    type         = "UserAssigned"
    identity_ids = [var.identity_id]
  }

  registry {
    server   = var.registry_server
    identity = var.identity_id
  }

  secret {
    name                = "db-password"
    key_vault_secret_id = var.db_password_secret_id
    identity            = var.identity_id
  }

  secret {
    name                = "backend-token"
    key_vault_secret_id = var.unleash_token_secret_id
    identity            = var.identity_id
  }

  template {
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "unleash"
      image  = "${var.registry_server}/unleash:v1"
      cpu    = 0.5
      memory = "1Gi"

      env {
        name  = "DATABASE_HOST"
        value = var.db_host
      }
      env {
        name  = "DATABASE_NAME"
        value = var.unleash_db_name
      }
      env {
        name  = "DATABASE_USERNAME"
        value = var.db_username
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
    external_enabled = true
    target_port      = 4242
    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # The pipeline owns the image tag, Terraform owns everything else
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }
}

resource "azurerm_container_app" "flask" {
  name                         = "ca-flask"
  resource_group_name          = var.resource_group_name
  container_app_environment_id = azurerm_container_app_environment.main.id
  revision_mode                = "Single"
  workload_profile_name        = "Consumption"

  identity {
    type         = "UserAssigned"
    identity_ids = [var.identity_id]
  }

  registry {
    server   = var.registry_server
    identity = var.identity_id
  }

  secret {
    name                = "unleash-token"
    key_vault_secret_id = var.unleash_token_secret_id
    identity            = var.identity_id
  }
  secret {
    name                = "db-password"
    key_vault_secret_id = var.db_password_secret_id
    identity            = var.identity_id
  }
  secret {
    name                = "app-password"
    key_vault_secret_id = var.app_password_secret_id
    identity            = var.identity_id
  }
  secret {
    name                = "secret-key"
    key_vault_secret_id = var.secret_key_secret_id
    identity            = var.identity_id
  }
  secret {
    name  = "appinsights"
    value = var.app_insights_connection_string
  }

  template {
    # Always one running, so the first visitor doesn't wait for a cold start
    min_replicas = 1
    max_replicas = 1

    container {
      name   = "flask"
      image  = "${var.registry_server}/flask:v1"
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
      env {
        name  = "DATABASE_HOST"
        value = var.db_host
      }
      env {
        name  = "DATABASE_NAME"
        value = var.sparet_db_name
      }
      env {
        name  = "DATABASE_USERNAME"
        value = var.db_username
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
        name        = "APP_PASSWORD"
        secret_name = "app-password"
      }
      env {
        name        = "SECRET_KEY"
        secret_name = "secret-key"
      }
      env {
        name  = "PUBLIC_URL"
        value = var.public_url
      }
      env {
        name        = "APPLICATIONINSIGHTS_CONNECTION_STRING"
        secret_name = "appinsights"
      }

      # Is the process alive? Doesn't touch the database, so a paused database
      # doesn't make Azure restart the app.
      liveness_probe {
        transport = "HTTP"
        port      = 3000
        path      = "/static/theme.js"
      }
      # Ready for traffic? Also checks the database.
      readiness_probe {
        transport = "HTTP"
        port      = 3000
        path      = "/health"
      }
    }
  }

  ingress {
    external_enabled = true
    target_port      = 3000
    traffic_weight {
      percentage      = 100
      latest_revision = true
    }
  }

  # The pipeline owns the image tag, Terraform owns everything else
  lifecycle {
    ignore_changes = [template[0].container[0].image]
  }
}
