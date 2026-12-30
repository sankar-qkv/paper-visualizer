import katex from "katex";

/** Turn formula code (LaTeX) into HTML, or null if the code has a mistake. */
export function formulaHtml(latex: string, big: boolean): string | null {
  try {
    return katex.renderToString(latex, {
      displayMode: big,
      throwOnError: true,
      strict: "ignore", // small differences to LaTeX are fine
      // The code was written by an AI that read a stranger's PDF, so do not trust it:
      trust: false, // no links, pictures or HTML inside a formula
      maxExpand: 100, // no short code that grows until the browser hangs
      maxSize: 10, // nothing larger than 10 letters
    });
  } catch {
    return null;
  }
}
