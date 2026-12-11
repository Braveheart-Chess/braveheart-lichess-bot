# Braveheart Development image

The bot’s manually triggered Beacon workflow builds the published engine selected
in `jaws.yaml` and publishes one OCI digest. It reports the platform manifest,
engine executable and effective weights hashes, and the result of an isolated
short self-game. The weights lock records the published engine’s embedded net.
Update it alongside an engine pin change using the published engine bytes and
the engine’s UCI acknowledgement of the selected net.

`LICHESS_ENABLED=false` starts the service offline. The Development host still
resolves its scoped secret reference as part of startup. Use an inert
Development-only value and disable container networking. The smoke command
validates config and UCI, then plays both sides of a short endgame until a
chess result. Live mode uses the original Lichess entrypoint and its drain
behavior.

Pull requests that change the candidate build run the offline verifier on a
GitHub-hosted Linux runner. It hashes the loaded image config and checks it
against the selected OCI manifest before starting the container. A separate
pull request job downloads the exact build artifact and runs the same transfer
checks as the publishing job, without AWS credentials.

The owner supplies the protected `JAWS_BEACON_PUBLIC_DEVELOPMENT_BINDING`
secret for the manual workflow on protected `main`. The GitHub-hosted
publishing job uses AWS IAM to submit the digest to the public Beacon API after
publishing the image to Development ECR. The workflow’s stable run ID binds
its immutable ECR tag, submitted digest and request ID. If the publishing job
fails, rerun that job to reuse the same image archive. A different candidate
starts a new workflow run.
