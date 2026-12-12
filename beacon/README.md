# Braveheart Development image

The bot’s manually triggered Beacon workflow builds the published engine selected
in `beacon/weights.json` and publishes one OCI digest. It reports the platform manifest,
engine executable and effective weights hashes, and the result of an isolated
short self-game. The weights lock records the published engine’s embedded net.
Update the version and hashes together using the published engine bytes and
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

## Platform V2 deployment

`project.hcl` declares the named `release` operation and its acceptance
check. The platform owner grants the route, image source and service.
CI continues to build the engine release selected in `beacon/weights.json` and submit
the finished image digest once. Engine strength evaluation runs in the
engine repository.

An enrolled worker runs `beacon/acceptance.py --stage dev|prod --image DIGEST RECEIPT`
using the owner-pinned acceptance revision. The normal pin is the bot source
revision associated with the submitted image. The handler
supplies the stage, running image and engine digests, readiness, singleton
status and independent archive evidence. Development still requires the
offline game. Production requires the expected identity, an uninterrupted
five-minute bake and an independent exact-version read of a create-only
archive probe written by the running target. The probe is separate from
game records. Its SHA-256 covers compact, sorted JSON with the approval UUID
(`attempt`), `image_digest`, `phase` set to `forward` and numeric `schema` 1.
The handler binds the receipt to the active approval. No opponent is needed.
The check reads the receipt and weights lock locally.
