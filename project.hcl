contract_version = "0.11.0"
project          = "braveheart-lichess-bot"

deployment "release" {
  inputs = { acceptance_test = ".jaws/acceptance.py" }
}
