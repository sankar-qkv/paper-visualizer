import assert from "node:assert/strict";
import { test } from "node:test";

import { formulaHtml } from "./formula.ts";

test("a correct formula becomes HTML", () => {
  assert.match(formulaHtml(String.raw`\frac{QK^T}{\sqrt{d_k}}`, true)!, /<mfrac>/);
});

test("a mistake gives null, so the page can show the code instead", () => {
  assert.equal(formulaHtml(String.raw`\frac{a}{`, true), null);
  assert.equal(formulaHtml(String.raw`\nonsense{a}`, true), null);
});

test("a formula cannot add links, pictures or HTML", () => {
  for (const latex of [
    String.raw`\href{javascript:alert(1)}{x}`,
    String.raw`\url{https://example.com}`,
    String.raw`\includegraphics{https://example.com/x.png}`,
    String.raw`\htmlStyle{position:fixed}{x}`,
    String.raw`\text{<img src=x onerror=alert(1)>}`,
  ]) {
    assert.doesNotMatch(formulaHtml(latex, true) ?? "", /<(a|img|script)\b|style="[^"]*position:\s*fixed/, latex);
  }
});

test("code that grows without end is stopped", () => {
  assert.equal(formulaHtml(String.raw`\def\a{\a\a}\a`, true), null);
});
