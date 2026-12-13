import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { copyFileSync, lstatSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";

test("the release has one regular JAWS request at the reviewed path", () => {
  assert.ok(lstatSync(".jaws").isDirectory());
  assert.ok(lstatSync(".jaws/project.hcl").isFile());
  for (const other of ["project.hcl", "jaws.hcl", ".jaws/jaws.hcl"]) {
    assert.equal(lstatSync(other, {throwIfNoEntry: false}), undefined, other);
  }
});

const project = readFileSync(".jaws/project.hcl", "utf8");
const hook = project.match(/acceptance_test\s*=\s*"([^"]+)"/)[1];
assert.equal(hook, ".jaws/acceptance.py");
const lock = JSON.parse(readFileSync(".jaws/weights.json"));
const image = "sha256:" + "a".repeat(64);
const attempt = "12345678-1234-4567-8123-123456789012";
const body = JSON.stringify({attempt, image_digest: image, phase: "forward", schema: 1});
const probe = {version: "version-A", independent_readback: true,
  sha256: "sha256:" + createHash("sha256").update(body).digest("hex")};
const receipt = {stage: "prod", attempt, image_digest: image, identity_verified: true,
  engine_release: lock.engine_version, executable_digest: lock.executable_sha256,
  effective_weights_digest: lock.weights_sha256, ready: true, single_healthy_target: true,
  bake_seconds: 300, archive_probe: probe};

function check(changes, expected, withLock = true) {
  const data = {...receipt, ...changes};
  const dir = mkdtempSync(join(tmpdir(), "acceptance-"));
  try {
    copyFileSync(hook, join(dir, "acceptance.py"));
    if (withLock) copyFileSync(".jaws/weights.json", join(dir, "weights.json"));
    const path = join(dir, "receipt.json");
    writeFileSync(path, JSON.stringify(data));
    const result = spawnSync("python3", ["-I", "acceptance.py", "--stage", data.stage,
      "--image", image, path], {cwd: dir, encoding: "utf8"});
    assert.equal(result.status, expected, result.stderr);
    if (expected === 0) {
      assert.deepEqual(JSON.parse(result.stdout), {outcome: "pass", stage: data.stage, image_digest: image});
    } else {
      assert.match(result.stderr, /Braveheart acceptance held/);
    }
  } finally {
    rmSync(dir, {recursive: true});
  }
}

test("Production needs a healthy baked target and exact archive proof without a game", () => {
  check({}, 0);
  check({}, 1, false);
  for (const change of [{attempt: attempt.replace("1","2")}, {identity_verified: false},
    {bake_seconds: 299}, {bake_seconds: "300"}, {engine_release: "latest"}, {image_digest: "other"}, {ready: false}, {single_healthy_target: false},
    {effective_weights_digest: image}, {executable_digest: image}, {archive_probe: undefined},
    ...[{version: "null"}, {version: ""}, {independent_readback: false}, {sha256: image}]
      .map(fields => ({archive_probe: {...probe, ...fields}}))]) check(change, 1);
});

test("Development still requires the completed offline game", () => {
  check({stage: "dev"}, 1);
  const game = {live: false, completed: true, result: "1-0", independent_readback: true, pgn_digest: image};
  check({stage: "dev", archived_game: game}, 0);
  for (const fields of [{live: true}, {completed: false}, {result: "*"},
    {independent_readback: false}, {pgn_digest: "invalid"}]) {
    check({stage: "dev", archived_game: {...game, ...fields}}, 1);
  }
});
