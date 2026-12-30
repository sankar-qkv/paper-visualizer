import assert from "node:assert/strict";
import { test } from "node:test";

import { findQuote } from "./find-quote.ts";

/** The words that would be marked, page by page. */
function marked(quote: string, pages: string[][]) {
  return findQuote(quote, pages)?.map((marks, page) =>
    marks.map(({ piece, start, end }) => pages[page][piece].slice(start, end)),
  );
}

test("a quote over several lines, with a hyphen and different signs", () => {
  const page = ["An attention func-", "tion can be “described” as map", "ping a query. More."];
  assert.deepEqual(marked('attention function can be "described" as mapping a query', [page]), [
    ["attention func", "tion can be “described” as map", "ping a query"],
  ]);
});

test("joined letters such as ﬁ are the same as fi", () => {
  assert.deepEqual(marked("the first efficient model", [["We use the ﬁrst eﬃcient model here"]]), [
    ["the ﬁrst eﬃcient model"],
  ]);
});

test("a quote that continues on the next page, after the page number", () => {
  const pages = [["the values are divided by the square", "4"], ["Title of the paper", "root of the dimension dk"]];
  assert.deepEqual(marked("values are divided by the square root of the dimension", pages), [
    ["values are divided by the square"],
    ["root of the dimension"],
  ]);
});

test("a formula inside the quote may differ", () => {
  const page = ["we divide each score by ", "√", "d", "k", " and apply a softmax function to it"];
  assert.deepEqual(marked("we divide each score by pdk and apply a softmax function to it", [page]), [
    ["we divide each score by", "d", "k", "and apply a softmax function to it"],
  ]);
});

test("a quote that is not there marks nothing", () => {
  assert.equal(findQuote("large systems are always better than small ones", [["We propose a small system."]]), null);
  assert.equal(findQuote("???", [["What???"]]), null);
});
