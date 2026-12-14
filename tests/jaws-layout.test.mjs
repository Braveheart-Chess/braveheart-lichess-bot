import { test } from "node:test";
import assert from "node:assert/strict";
import { lstatSync } from "node:fs";

test("the release has one regular JAWS request at the reviewed path", () => {
  assert.ok(lstatSync(".jaws").isDirectory());
  assert.ok(lstatSync(".jaws/project.hcl").isFile());
  assert.ok(lstatSync(".jaws/pipeline.hcl").isFile());
  for (const other of ["project.hcl", "jaws.hcl", ".jaws/jaws.hcl"]) {
    assert.equal(lstatSync(other, {throwIfNoEntry: false}), undefined, other);
  }
});
