# Braveheart bot release checks

## From pull request to Production

**Pull requests stop at the image check.** After merge, the owner starts a fresh
[candidate build](../.github/workflows/beacon-development.yml) on protected
`main`. That workflow calls the JAWS Core
[container release workflow](https://github.com/Jaws-Platform/core/blob/main/docs/container-release.md),
which reads the pipeline in [project.hcl](project.hcl). Beacon takes the same
image digest through every stage written there. Neither a merge nor a Release
Please tag deploys the bot.

```mermaid
flowchart TD
    PR([Pull request]) --> CI["CI • commits and PR title<br/>Ruff, tests, ShellCheck<br/>run.sh --check"]
    PR -->|Build inputs change| Build
    Manual([Manual dispatch on main]) --> Build
    Build["JAWS checks project.hcl<br/>and builds the Dockerfile<br/>build.py checks engine and weights"] --> Smoke
    Smoke["Image check: bot.py smoke<br/>Offline UCI, loaded net<br/>and legal self-game"]
    Smoke -->|Pull request| Stop([Checks only • no publish])
    Smoke -->|Manual dispatch| Publish["JAWS publishes to Dev<br/>One digest to Beacon"]
    Publish --> Dev["Development • offline<br/>Image check: bot.py smoke<br/>in the deployed container"]
    Dev -->|Fails| Back([Development goes back])
    Dev -->|Passes + owner signs| Prod["Production • live<br/>5 healthy minutes"]
    Prod -->|Fails| Restore([Production goes back])
    Prod -->|Passes| Done([Release complete])
```

Development runs the image check again in the deployed container, with no
network. Production runs no command from this repository. It needs the owner's
signed approval and then five minutes without a restart. Five minutes is this
repository's choice, from the 5 to 30 that the owner allows. When a stage fails,
Beacon puts it back on the image it ran before.

**To change a value,** edit [project.hcl](project.hcl) in a pull request. CI
compares it with [pipeline.hcl](pipeline.hcl), a copy of the owner's template,
and names the line that does not fit. Do not edit the copy: the owner makes a
new one when the template changes.

## What the bot owns

JAWS owns the build, artifact transfer, publication and Beacon submission.
This repository owns what goes into the image and the one command that checks
it. [project.hcl](project.hcl) names the stages and the [Dockerfile](../Dockerfile), which JAWS
builds once for linux/amd64. That image is the one published and promoted.

The Dockerfile's `io.github.jaws-platform.check.v1` label names the check,
`bot.py smoke`. JAWS runs it with no network and reads its exit code before
anything is published. The check validates the bot configuration, the engine and
its weights, and plays a legal game to a result. On failure the reason is in the
workflow's job summary. Development runs the same command in the deployed
container. [How image checks work](https://github.com/Jaws-Platform/contract/blob/main/docs/image-check.md)

Validate [project.hcl](project.hcl) from the repository root with the owner's
trusted platform file:

```sh
jaws core validate --platform "$PLATFORM_HCL" --project .
```

## Files and settings

| File | Purpose and defaults |
| --- | --- |
| [weights.json](weights.json) | The launcher and the image share one published version. The Linux executable digest, embedded net ID, byte offset, length and weights digest identify the approved engine. Update them together following [the pin procedure](../CONTRIBUTING.md#moving-to-a-new-engine-release). |
| [build.py](build.py) | Image build stage. Downloads the pinned Linux release, checks it against its checksum sidecar and the lock, and stages only the executable. |
| [bot.py](bot.py) | Image entrypoint at `/opt/beacon_bot.py`. Offline UCI timeout defaults to 10 seconds, search depth to 10 plies and game limit to 40 plies. The starting position must be legal and playable. Both sides must move and the game must finish. |
| [image/entrypoint.py](image/entrypoint.py) | Renders lichess-bot's config from `config.yml` and the environment, then starts lichess-bot. Formerly the JAWS V1 template's. |
| [runtime.py](runtime.py) | Shared readiness and missing-secret messages, limit validation and byte checks. The image gets this helper and the lock at `/opt/braveheart-weights.json`. |
| [weights.py](weights.py) | Reads and validates the lock. The launcher, the image build and the tests use it. |
| [requirements.txt](requirements.txt) and [ruff.toml](ruff.toml) | Pinned local and CI test tools, formatting and Google docstring rules. |
| [tests/](tests/) | Python tests use synthetic archives and UCI replies. |

Edit the settings at the top of the relevant Python file in a pull request.
Timeouts and search depth take positive integers. Allow at
least two plies. Keep live bot options in [config.yml](../config.yml).
Stage secrets, identity and enrollment remain external.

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

To run the image check that the release workflow runs, use Docker with
linux/amd64 support and a [JAWS Core](https://github.com/Jaws-Platform/core/releases)
build that has `jaws core check`:

```sh
docker build --platform linux/amd64 -t braveheart-candidate:local .
jaws core check --image braveheart-candidate:local
```

Keep local evidence private.
