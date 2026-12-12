# Azure Front Door in front of the Flask app: HTTPS with a certificate that
# Azure creates and renews, HTTP redirected to HTTPS, and the custom domain.
# The DNS zone itself lives in bootstrap, so it is only read here.

data "azurerm_dns_zone" "main" {
  name                = var.dns_zone_name
  resource_group_name = var.dns_zone_resource_group
}

resource "azurerm_cdn_frontdoor_profile" "main" {
  name                = "afd-unleash-dev"
  resource_group_name = var.resource_group_name
  sku_name            = "Standard_AzureFrontDoor"
}

# Front Door's own address, e.g. tm-omertiftikci-xxxx.azurefd.net
resource "azurerm_cdn_frontdoor_endpoint" "main" {
  name                     = "tm-omertiftikci"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.main.id
}

# The apps behind Front Door, and how it checks that they are alive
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
  host_name                      = var.origin_host
  origin_host_header             = var.origin_host
  certificate_name_check_enabled = true
  weight                         = 1000
}

# The custom domain, with a managed certificate
resource "azurerm_cdn_frontdoor_custom_domain" "tm" {
  name                     = "tm-omertiftikci-com"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.main.id
  dns_zone_id              = data.azurerm_dns_zone.main.id
  host_name                = "${var.subdomain}.${var.dns_zone_name}"

  tls {
    certificate_type = "ManagedCertificate"
    minimum_version  = "TLS12"
  }
}

# Proves to Azure that I own the domain, so it can issue the certificate
resource "azurerm_dns_txt_record" "tm_validation" {
  name                = "_dnsauth.${var.subdomain}"
  zone_name           = data.azurerm_dns_zone.main.name
  resource_group_name = data.azurerm_dns_zone.main.resource_group_name
  ttl                 = 3600

  record {
    value = azurerm_cdn_frontdoor_custom_domain.tm.validation_token
  }
}

# Sends all traffic to Flask, over HTTPS only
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

# Points tm.<domain> to Front Door. Created last, when everything else is ready.
resource "azurerm_dns_cname_record" "tm" {
  name                = var.subdomain
  zone_name           = data.azurerm_dns_zone.main.name
  resource_group_name = data.azurerm_dns_zone.main.resource_group_name
  ttl                 = 3600
  record              = azurerm_cdn_frontdoor_endpoint.main.host_name

  depends_on = [
    azurerm_cdn_frontdoor_route.flask,
    azurerm_cdn_frontdoor_custom_domain_association.tm,
  ]
}
