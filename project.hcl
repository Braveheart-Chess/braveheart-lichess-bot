contract_version = "0.11.0"
project          = "braveheart-lichess-bot"

deployment "release" {
  inputs = { acceptance_test = "beacon/acceptance.py" }
}
