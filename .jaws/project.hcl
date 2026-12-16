contract_version = "0.22.0"
project          = "braveheart-lichess-bot"

# One image goes through these stages in this order. Within a stage the order is
# always: approval, deploy, check, healthy_for.
deployment "release" {
  pipeline = "lichess-bot-release"

  build {
    dockerfile = "Dockerfile"
    check      = "image" # the command in the Dockerfile's check label
  }

  # Offline, without a Lichess token.
  stage "dev" {
    check = "image" # the same command, in the deployed container
  }

  # Live on Lichess. A running game finishes before the new bot starts.
  stage "prod" {
    approval    = "platform-owner"
    healthy_for = "10m" # without a restart. The owner allows 5m to 30m
  }
}
