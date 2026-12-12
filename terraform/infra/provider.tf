terraform {
  required_version = ">= 1.5"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "azurerm" {
    resource_group_name  = "rg-unleash-terraform"
    storage_account_name = "omerunleashtfstate"
    container_name       = "tfstate"
    key                  = "infra.tfstate"
  }
}

provider "azurerm" {
  features {
    # Application Insights creates an alert rule of its own that Terraform doesn't
    # know about. Without this, destroy can't delete the resource group.
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }

  # The providers are already registered on the subscription
  resource_provider_registrations = "none"
}
