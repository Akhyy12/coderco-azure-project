# Logs, an availability test and email alerts.

resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

# Who gets alerted, and how
resource "azurerm_monitor_action_group" "main" {
  name                = "ag-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  short_name          = "unleashdev"

  email_receiver {
    name          = "omer"
    email_address = var.alert_email
  }
}

# Application Insights: collects the results of the availability test
resource "azurerm_application_insights" "main" {
  name                = "appi-unleash-dev"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  workspace_id        = azurerm_log_analytics_workspace.main.id
  application_type    = "web"
}

# Visits the site from outside, from three locations in Europe
resource "azurerm_application_insights_standard_web_test" "tm" {
  name                    = "webtest-tm-omertiftikci"
  resource_group_name     = azurerm_resource_group.main.name
  location                = azurerm_resource_group.main.location
  application_insights_id = azurerm_application_insights.main.id
  geo_locations           = ["emea-nl-ams-azr", "emea-gb-db3-azr", "emea-fr-pra-edge"]
  frequency               = 900 # every 15 minutes
  timeout                 = 30
  enabled                 = true

  request {
    url = "https://tm.omertiftikci.com/"
  }

  validation_rules {
    expected_status_code        = 200
    ssl_check_enabled           = true
    ssl_cert_remaining_lifetime = 7 # alert if the certificate expires within 7 days
  }

  # Azure adds a tag of its own automatically, ignore it
  lifecycle {
    ignore_changes = [tags]
  }
}

# Alert 1: the site does not respond from at least 2 of 3 locations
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

# Alert 2: the Unleash container has restarted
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
