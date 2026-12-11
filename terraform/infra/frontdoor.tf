# Azure Front Door: HTTPS with a managed certificate on tm.omertiftikci.com,
# in front of the Flask app. The DNS zone itself lives in bootstrap.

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
  host_name                      = azurerm_container_app.flask.ingress[0].fqdn
  origin_host_header             = azurerm_container_app.flask.ingress[0].fqdn
  certificate_name_check_enabled = true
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
