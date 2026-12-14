# Generated from the platform owner's template. It shows the limits and grants nothing.
contract_version = "0.22.0"

pipeline "lichess-bot-release" {
  workload = "container-service"

  build {
    dockerfile = { any = true }
    check      = "image"
  }

  stage "dev" {
    check = "image"
  }

  stage "prod" {
    approval    = "platform-owner"
    healthy_for = { min = "5m", max = "30m" }
  }
}
