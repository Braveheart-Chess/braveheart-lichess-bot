contract_version = "0.18.0"
project          = "braveheart-lichess-bot"

deployment "release" {
  inputs = {
    dockerfile      = "Dockerfile"
    smoke_test      = ".jaws/verify_image.py"
    acceptance_test = ".jaws/acceptance.py"
  }
}
