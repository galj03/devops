terraform {
  required_version = "= 1.12.6"

  required_providers {
    kind = {
      source  = "tehcyx/kind"
      version = "= 0.13.0"
    }
  }

  # The state path is supplied by scripts/p8_opentofu.py (-backend-config=path=...).
  backend "local" {}
}
