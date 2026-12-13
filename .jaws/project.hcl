contract_version = "0.19.0"
project          = "braveheart-lichess-bot"

deployment "release" {
  inputs = { dockerfile = "Dockerfile" }
}
