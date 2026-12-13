# Braveheart bot release checks

## From pull request to Production

**Pull requests stop at verification.** After merge, the owner starts a fresh
[candidate build](../.github/workflows/beacon-development.yml) on protected
`main`. Beacon promotes the same image digest from Development to Production.
Neither a merge nor a Release Please tag deploys the bot.

```mermaid
flowchart TD
    PR([Pull request]) --> CI["CI • commits and PR title<br/>Ruff, tests, ShellCheck<br/>run.sh --check"]
    PR -->|Build inputs change| Build
    Manual([Manual dispatch on main]) --> Build
    Build["build.py<br/>Check engine and weights<br/>Build Linux image"] --> Smoke
    Smoke["verify_image.py + bot.py<br/>Offline UCI, loaded net<br/>and legal self-game"] --> Transfer
    Transfer["Verify artifact transfer<br/>Digest and file hashes"]
    Transfer -->|Pull request| Stop([Checks only • no publish])
    Transfer -->|Manual dispatch| Publish["Core publishes to Dev<br/>One digest to Beacon"]
    Publish --> Dev["Development • offline<br/>acceptance.py --stage dev<br/>Check archived game"]
    Dev -->|Pass + owner approval| Prod["Production • live<br/>acceptance.py --stage prod<br/>Identity, 5 min healthy<br/>Versioned archive probe"]
    Prod -->|Checks pass| Done([Promotion complete])
```

Both stages check that exactly one healthy target runs the approved image,
engine and weights. A failed [acceptance check](#deployment-receipt) holds
promotion.

## Where the bot finds its JAWS files

This repository keeps its JAWS files in `.jaws/`. Start at the repository root.
The launcher resolves the directory relative to `run.sh`. The Python scripts
find the lock next to themselves, even when called from another directory.
A missing or malformed default lock stops setup. The local launcher still
supports [explicit engine overrides](../README.md#which-engine-plays).

[project.hcl](project.hcl) is the only V2 request. From the repository root,
validate it with the owner's trusted platform file and Core v0.24.0.

```sh
jaws core validate --platform "$PLATFORM_HCL" --project .jaws/project.hcl
```

For earlier revisions use `--project project.hcl`. Keep the release hook
`.jaws/acceptance.py` relative to the repository root. Stage the declaration
by its exact path and package the hook with its sibling `weights.json` from
the same reviewed revision. Recheck those paths before dispatch. Beacon
receives a digest and does not search the checkout for scripts.

## Files and settings

| File | Purpose and defaults |
| --- | --- |
| [weights.json](weights.json) | The launcher and build share one published version. The Linux executable digest, embedded net ID, byte offset, length and weights digest identify the approved engine. Update them together following [the pin procedure](../CONTRIBUTING.md#moving-to-a-new-engine-release). |
| [build.py](build.py) | Checks the published Linux archive, executable and net, then builds a Linux amd64 OCI archive. `ENGINE_SETTINGS` sets offline Hash to 256 MiB (1–4096) and Move Overhead to 500 ms (0–5000). |
| [bot.py](bot.py) | Image entrypoint at `/opt/beacon_bot.py`. Offline UCI timeout defaults to 10 seconds, search depth to 10 plies and game limit to 40 plies. The starting position must be legal and playable. Both sides must move and the game must finish. |
| [runtime.py](runtime.py) | Shared readiness and missing-secret messages, limit validation and byte checks. The image gets this helper and the lock at `/opt/braveheart-weights.json`. |
| [verify_image.py](verify_image.py) | Matches the OCI index, platform manifest and loaded config. Checks offline behavior, engine settings and PGN evidence. Command, startup and smoke limits default to 120, 30 and 90 seconds. Poll every 250 ms with 10 seconds for logs and 20 for cleanup. |
| [acceptance.py](acceptance.py) | Standalone deployment gate. Validates the adjacent lock and an enrolled handler's receipt. The launcher and build also use its lock reader. |
| [requirements.txt](requirements.txt) and [ruff.toml](ruff.toml) | Pinned local and CI test tools, formatting and Google docstring rules. The image gets its runtime dependencies from the pinned template. |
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
Python checks. The launcher downloads public dependencies on first use and
checks the configured UCI options without contacting Lichess.

For the full image check, use an AVX2-capable Linux amd64 runtime, Docker
Buildx with a container builder, Skopeo, Git and GitHub CLI. Use the exact
template revision from the [candidate workflow](../.github/workflows/beacon-development.yml).
The following commands read that pin with the installed PyYAML dependency.

```sh
work="$(mktemp -d)"
ref="$(python -c 'import yaml; print(yaml.safe_load(open(".github/workflows/beacon-development.yml"))["jobs"]["build"]["steps"][1]["with"]["ref"])')"
git init -q "$work/template"
git -C "$work/template" fetch --depth=1 https://github.com/Jaws-Platform/jaws.git "$ref"
git -C "$work/template" checkout FETCH_HEAD -- src/jaws/kinds/lichess_bot
export BUILDX_BUILDER="$(docker buildx create --driver docker-container)"
python .jaws/build.py "$work/template/src/jaws/kinds/lichess_bot" "$work/downloads" "$work/candidate"
python .jaws/verify_image.py "$work/candidate"
docker buildx rm "$BUILDX_BUILDER"
unset BUILDX_BUILDER
```

Use a new output directory for each build. Only the engine, config, pinned
entrypoint, wrapper, runtime helper and lock enter the generated Dockerfile's
context. The verifier reads `build.json`, `inputs.json` and `image.oci.tar`
and writes `evidence.json` on success. Keep local output and receipts private.

## From pull request to deployment

1. Changes to `.jaws/**`, the candidate workflow, launcher or
   bot config run a read-only build. The smoke test disables pulls and
   networking, rejects startup without a stage secret, then uses an inert
   fixture with `LICHESS_ENABLED=false`. It checks readiness, direct UCI,
   the selected embedded net and a legal self-game without a restart.
2. CI uploads only `image.oci.tar` and `evidence.json` from the runner's
   temporary directory. A separate unprivileged job downloads one artifact
   by ID, checks both file hashes and compares the recorded image digest.
3. Only a manual dispatch on protected `main` can publish. After the same
   transfer checks, the pinned Core action uses the protected
   `JAWS_BEACON_PUBLIC_DEVELOPMENT_BINDING` and OIDC to publish to Development
   and submit one digest to Beacon. The run ID fixes the tag and request ID.
   Retry a failed publishing job with the same artifact. A changed candidate
   needs a new run. Merges and Release Please tags do not deploy.
4. Development uses the image offline with a scoped, inert secret. Production
   needs separate approval for the same digest. Live startup delegates to
   the pinned entrypoint. SIGINT drains the current game before exit.
   Only one process may hold the live identity. Engine strength testing
   remains in the engine repository.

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
