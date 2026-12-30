// Finds a quote in the text of PDF pages. PDF.js gives a page as many small pieces of text, often only part of a line.

/** Letters start (included) to end (not included) of one piece of text on a page. */
export type Mark = { piece: number; start: number; end: number };

const SHORTEST = 12; // letters. Shorter parts could match in a wrong place.
const ENOUGH = 0.6; // when less than this part of the quote is found, we say that it was not found

type Letters = { text: string; places: { piece: number; at: number }[] };

/** Only letters and digits, because spaces, line breaks, hyphens and quotation marks often differ. */
function simplify(pieces: string[]): Letters {
  let text = "";
  const places: Letters["places"] = [];
  pieces.forEach((words, piece) => {
    let at = 0;
    for (const sign of words) {
      for (const letter of sign.normalize("NFKC").toLowerCase()) {
        if (/[\p{L}\p{N}]/u.test(letter)) {
          text += letter;
          for (let i = 0; i < letter.length; i++) places.push({ piece, at });
        }
      }
      at += sign.length;
    }
  });
  return { text, places };
}

/** How many letters at the start of the quote can be found together in this text? */
function longestStart(quote: string, text: string): number {
  let [low, high] = [0, quote.length];
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (text.includes(quote.slice(0, middle))) low = middle;
    else high = middle - 1;
  }
  return low;
}

/**
 * Where is the quote? Returns the marks for each page (the first page has index 0), or null if it is not there.
 * A quote may continue on the next page, or be interrupted by a footnote, so it is searched part by part.
 */
export function findQuote(quote: string, pages: string[][]): Mark[][] | null {
  const wanted = simplify([quote]).text;
  if (!wanted) return null;
  const letters = pages.map(simplify);
  const marks: Mark[][] = pages.map(() => []);
  let rest = wanted;
  let found = 0;

  while (rest) {
    let best = { page: -1, length: 0 };
    letters.forEach(({ text }, page) => {
      const length = longestStart(rest, text);
      if (length > best.length) best = { page, length };
    });
    if (best.length < Math.min(SHORTEST, wanted.length)) {
      rest = rest.slice(1); // skip a letter that the PDF has differently, for example in a formula
      continue;
    }
    const { text, places } = letters[best.page];
    const start = text.indexOf(rest.slice(0, best.length));
    marks[best.page].push(...toMarks(places.slice(start, start + best.length)));
    found += best.length;
    rest = rest.slice(best.length);
  }
  return found >= wanted.length * ENOUGH ? marks : null;
}

function toMarks(places: Letters["places"]): Mark[] {
  const marks: Mark[] = [];
  for (const { piece, at } of places) {
    const last = marks.at(-1);
    if (last?.piece === piece) last.end = at + 1;
    else marks.push({ piece, start: at, end: at + 1 });
  }
  return marks;
}
