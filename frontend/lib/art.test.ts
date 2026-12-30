import assert from "node:assert/strict";
import { test } from "node:test";

import { draw, kindFor } from "./art.ts";

const papers = Array.from({ length: 60 }, (_, number) => `paper-${number}`);

test("a paper always gets the same drawing, and other papers get others", () => {
  assert.deepEqual(draw("paper-1"), draw("paper-1"));
  assert.equal(new Set(papers.map((id) => JSON.stringify(draw(id)))).size, papers.length);
});

test("every drawing has only real numbers", () => {
  for (const id of papers) {
    const text = JSON.stringify(draw(id)); // JSON writes null for a broken number
    assert.ok(text.length > 100 && !/null|NaN|Infinity/.test(text), id);
  }
});

test("a step gets a drawing only when a word clearly fits", () => {
  assert.equal(kindFor("Softmax turns scores into shares"), "shares");
  assert.equal(kindFor("Compute the gradient"), "valley");
  assert.equal(kindFor("The players share a ball"), null);
  assert.equal(kindFor("Collect the data"), null);
});
