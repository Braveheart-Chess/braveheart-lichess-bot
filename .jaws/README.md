# Braveheart bot release checks

## From pull request to Production

**Pull requests stop at the smoke test.** After merge, the owner starts a fresh
[candidate build](../.github/workflows/beacon-development.yml) on protected
`main`. That workflow calls the JAWS Core
[container release workflow](https://github.com/Jaws-Platform/core/blob/main/docs/container-release.md),
which reads the inputs in [project.hcl](project.hcl). Beacon promotes the
same image digest from Development to Production. Neither a merge nor a
Release Please tag deploys the bot.

```mermaid
flowchart TD
    PR([Pull request]) --> CI["CI • commits and PR title<br/>Ruff, tests, ShellCheck<br/>run.sh --check"]
    PR -->|Build inputs change| Build
    Manual([Manual dispatch on main]) --> Build
    Build["JAWS builds the Dockerfile<br/>build.py checks engine and weights"] --> Smoke
    Smoke["verify_image.py + bot.py<br/>Offline UCI, loaded net<br/>and legal self-game"]
    Smoke -->|Pull request| Stop([Checks only • no publish])
    Smoke -->|Manual dispatch| Publish["JAWS publishes to Dev<br/>One digest to Beacon"]
    Publish --> Dev["Development • offline<br/>acceptance.py --stage dev<br/>Check archived game"]
    Dev -->|Pass + owner approval| Prod["Production • live<br/>acceptance.py --stage prod<br/>Identity, 5 min healthy<br/>Versioned archive probe"]
    Prod -->|Checks pass| Done([Promotion complete])
```

Both stages check that exactly one healthy target runs the approved image,
engine and weights. A failed [acceptance check](#deployment-receipt) holds
promotion.

## What the bot owns

JAWS owns the build, artifact transfer, publication and Beacon submission.
This repository owns what goes into the image and how to check it.
[project.hcl](project.hcl) names three files:

| Input | File | Runs |
| --- | --- | --- |
| `dockerfile` | [Dockerfile](../Dockerfile) | JAWS builds it once for linux/amd64. That image is the one published and promoted. |
| `smoke_test` | [verify_image.py](verify_image.py) | In CI against the built image, offline, before anything is published. |
| `acceptance_test` | [acceptance.py](acceptance.py) | After each stage deploys, against the running bot. |

Validate [project.hcl](project.hcl) from the repository root with the owner's
trusted platform file:

```sh
jaws core validate --platform "$PLATFORM_HCL" --project .
```

## Files and settings

| File | Purpose and defaults |
| --- | --- |
| [weights.json](weights.json) | The launcher and the image share one published version. The Linux executable digest, embedded net ID, byte offset, length and weights digest identify the approved engine. Update them together following [the pin procedure](../CONTRIBUTING.md#moving-to-a-new-engine-release). |
| [build.py](build.py) | Image build stage. Downloads the pinned Linux release, checks it against its checksum sidecar and the lock, and stages only the executable. `ENGINE_SETTINGS` sets offline Hash to 256 MiB (1–4096) and Move Overhead to 500 ms (0–5000). |
| [bot.py](bot.py) | Image entrypoint at `/opt/beacon_bot.py`. Offline UCI timeout defaults to 10 seconds, search depth to 10 plies and game limit to 40 plies. The starting position must be legal and playable. Both sides must move and the game must finish. |
| [image/entrypoint.py](image/entrypoint.py) | Renders lichess-bot's config from `config.yml` and the environment, then starts lichess-bot. Formerly the JAWS V1 template's. |
| [runtime.py](runtime.py) | Shared readiness and missing-secret messages, limit validation and byte checks. The image gets this helper and the lock at `/opt/braveheart-weights.json`. |
| [verify_image.py](verify_image.py) | Smoke test. Reads `JAWS_IMAGE` and `JAWS_IMAGE_DIGEST`, checks offline behavior, engine settings and PGN evidence, and writes `JAWS_EVIDENCE`. Command, startup and smoke limits default to 120, 30 and 90 seconds. Poll every 250 ms with 10 seconds for logs and 20 for cleanup. |
| [acceptance.py](acceptance.py) | Standalone deployment gate. Validates the adjacent lock and an enrolled handler's receipt. The launcher and build also use its lock reader. |
| [requirements.txt](requirements.txt) and [ruff.toml](ruff.toml) | Pinned local and CI test tools, formatting and Google docstring rules. |
| [tests/](tests/) | Python tests use synthetic archives, UCI replies and Docker results. Node runs the receipt CLI in isolation with only the hook and lock. |

Edit the settings at the top of the relevant Python file in a pull request.
Timeouts, polling intervals and search depth take positive integers. Allow at
least two plies. Keep live bot options in [config.yml](../config.yml).
Stage secrets, identity and enrollment remain external. The acceptance
requirements have no runtime overrides.

## Local checks

Use Node 22 or newer and Python 3.12 from the repository root.

```sh
npm ci
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r .jaws/requirements.txt
npm run check:jaws
npm test
./run.sh --check
```

Run `python -m ruff format .jaws/*.py .jaws/tests/*.py` to apply formatting.
The local pre-commit hook and [CI](../.github/workflows/ci.yml) run the same
Python checks.

For the full image check, use an AVX2-capable Linux amd64 Docker host. This
is what the release workflow runs:

```sh
docker build --platform linux/amd64 -t braveheart-candidate:local .
JAWS_IMAGE=braveheart-candidate:local \
JAWS_IMAGE_DIGEST="$(docker image inspect braveheart-candidate:local --format '{{.Id}}')" \
JAWS_EVIDENCE="$(mktemp -d)/evidence.json" \
./.jaws/verify_image.py
```

Keep local evidence and receipts private.

## Deployment receipt

The owner pins the acceptance revision and supplies a stage, image digest
and receipt. The check runs locally with the standard library.

```sh
python -I .jaws/acceptance.py --stage dev --image "$DIGEST" "$RECEIPT"
```

Both stages require one healthy, ready target and exact image, stage, engine,
executable and effective weights. Development requires independent readback
of the completed offline game. Production (`--stage prod`) requires verified
identity, at least 300 uninterrupted seconds and independent exact-version
readback of a create-only archive probe. The probe hashes compact sorted
JSON containing the approval UUID (`attempt`), `image_digest`, `phase` set
to `forward` and numeric `schema` 1. It needs no opponent. A failed gate
holds promotion. Keep the last verified revision and digest available for
owner-controlled recovery.
