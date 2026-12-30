import assert from "node:assert/strict";
import { test } from "node:test";

import { isGeminiForbidden } from "./gemini-rules.ts";

const ask = ["documents", "1", "ask"];

test("new AI answers are refused where Google does not allow them", () => {
  for (const country of ["DE", "GB", "CH", "NO"]) assert.equal(isGeminiForbidden("POST", ask, country), true);
  assert.equal(isGeminiForbidden("POST", ["conversations", "1", "messages"], "FR"), true);
});

test("everything else stays allowed", () => {
  assert.equal(isGeminiForbidden("POST", ask, "IN"), false);
  assert.equal(isGeminiForbidden("POST", ask, null), false); // on the owner's PC
  assert.equal(isGeminiForbidden("GET", ["documents", "1", "analysis"], "DE"), false); // reading a ready overview
  assert.equal(isGeminiForbidden("POST", ["conversations"], "DE"), false);
});
