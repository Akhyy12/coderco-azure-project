# The resources used to live in the root folder. These blocks tell Terraform they
# have moved into modules, so nothing in Azure is destroyed and created again.
# They can be deleted once the move has been applied everywhere.

moved {
  from = azurerm_virtual_network.main
  to   = module.network.azurerm_virtual_network.main
}

moved {
  from = azurerm_subnet.apps
  to   = module.network.azurerm_subnet.apps
}

moved {
  from = azurerm_subnet.db
  to   = module.network.azurerm_subnet.db
}

moved {
  from = random_password.db
  to   = module.database.random_password.db
}

moved {
  from = azurerm_private_dns_zone.postgres
  to   = module.database.azurerm_private_dns_zone.postgres
}

moved {
  from = azurerm_private_dns_zone_virtual_network_link.postgres
  to   = module.database.azurerm_private_dns_zone_virtual_network_link.postgres
}

moved {
  from = azurerm_postgresql_flexible_server.main
  to   = module.database.azurerm_postgresql_flexible_server.main
}

moved {
  from = azurerm_postgresql_flexible_server_database.unleash
  to   = module.database.azurerm_postgresql_flexible_server_database.unleash
}

moved {
  from = azurerm_postgresql_flexible_server_database.sparet
  to   = module.database.azurerm_postgresql_flexible_server_database.sparet
}

moved {
  from = azurerm_key_vault.main
  to   = module.keyvault.azurerm_key_vault.main
}

moved {
  from = azurerm_role_assignment.kv_me
  to   = module.keyvault.azurerm_role_assignment.kv_me
}

moved {
  from = azurerm_key_vault_secret.db_password
  to   = module.keyvault.azurerm_key_vault_secret.db_password
}

moved {
  from = random_password.unleash_token
  to   = module.keyvault.random_password.unleash_token
}

moved {
  from = azurerm_key_vault_secret.unleash_backend_token
  to   = module.keyvault.azurerm_key_vault_secret.unleash_backend_token
}

moved {
  from = random_password.sparet_app
  to   = module.keyvault.random_password.sparet_app
}

moved {
  from = random_password.sparet_secret_key
  to   = module.keyvault.random_password.sparet_secret_key
}

moved {
  from = azurerm_key_vault_secret.sparet_app_password
  to   = module.keyvault.azurerm_key_vault_secret.sparet_app_password
}

moved {
  from = azurerm_key_vault_secret.sparet_secret_key
  to   = module.keyvault.azurerm_key_vault_secret.sparet_secret_key
}

moved {
  from = azurerm_container_registry.main
  to   = module.registry.azurerm_container_registry.main
}

moved {
  from = azurerm_user_assigned_identity.apps
  to   = module.identity.azurerm_user_assigned_identity.apps
}

moved {
  from = azurerm_role_assignment.acr_pull
  to   = module.identity.azurerm_role_assignment.acr_pull
}

moved {
  from = azurerm_role_assignment.kv_apps
  to   = module.identity.azurerm_role_assignment.kv_apps
}

moved {
  from = azurerm_log_analytics_workspace.main
  to   = module.monitoring.azurerm_log_analytics_workspace.main
}

moved {
  from = azurerm_monitor_action_group.main
  to   = module.monitoring.azurerm_monitor_action_group.main
}

moved {
  from = azurerm_application_insights.main
  to   = module.monitoring.azurerm_application_insights.main
}

moved {
  from = azurerm_application_insights_standard_web_test.tm
  to   = module.monitoring.azurerm_application_insights_standard_web_test.tm
}

moved {
  from = azurerm_monitor_metric_alert.site_down
  to   = module.monitoring.azurerm_monitor_metric_alert.site_down
}

moved {
  from = azurerm_monitor_metric_alert.unleash_restarts
  to   = module.monitoring.azurerm_monitor_metric_alert.unleash_restarts
}

moved {
  from = azurerm_container_app_environment.main
  to   = module.container_apps.azurerm_container_app_environment.main
}

moved {
  from = azurerm_container_app.unleash
  to   = module.container_apps.azurerm_container_app.unleash
}

moved {
  from = azurerm_container_app.flask
  to   = module.container_apps.azurerm_container_app.flask
}

moved {
  from = azurerm_cdn_frontdoor_profile.main
  to   = module.frontdoor.azurerm_cdn_frontdoor_profile.main
}

moved {
  from = azurerm_cdn_frontdoor_endpoint.main
  to   = module.frontdoor.azurerm_cdn_frontdoor_endpoint.main
}

moved {
  from = azurerm_cdn_frontdoor_origin_group.flask
  to   = module.frontdoor.azurerm_cdn_frontdoor_origin_group.flask
}

moved {
  from = azurerm_cdn_frontdoor_origin.flask
  to   = module.frontdoor.azurerm_cdn_frontdoor_origin.flask
}

moved {
  from = azurerm_cdn_frontdoor_custom_domain.tm
  to   = module.frontdoor.azurerm_cdn_frontdoor_custom_domain.tm
}

moved {
  from = azurerm_dns_txt_record.tm_validation
  to   = module.frontdoor.azurerm_dns_txt_record.tm_validation
}

moved {
  from = azurerm_cdn_frontdoor_route.flask
  to   = module.frontdoor.azurerm_cdn_frontdoor_route.flask
}

moved {
  from = azurerm_cdn_frontdoor_custom_domain_association.tm
  to   = module.frontdoor.azurerm_cdn_frontdoor_custom_domain_association.tm
}

moved {
  from = azurerm_dns_cname_record.tm
  to   = module.frontdoor.azurerm_dns_cname_record.tm
}
