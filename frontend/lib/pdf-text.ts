import type { PDFPageProxy } from "pdfjs-dist";

/** The text of a page, piece by piece, in the same order as the pieces that PDF.js puts on the page. */
export async function pieces(page: PDFPageProxy): Promise<string[]> {
  const { items } = await page.getTextContent();
  return items.flatMap((item) => ("str" in item ? [item.str] : []));
}
