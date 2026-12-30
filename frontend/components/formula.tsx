import "katex/dist/katex.min.css";

import { formulaHtml } from "@/lib/formula";

/** A formula, or its code if the code has a mistake. */
export function Formula({ latex, big = false }: { latex: string; big?: boolean }) {
  const html = formulaHtml(latex, big);
  if (html === null) return <code className="text-sm wrap-anywhere">{latex}</code>;
  // Safe here: KaTeX makes this HTML itself, and formula.ts allows no links, pictures or HTML.
  return <span className={big ? "block overflow-x-auto overflow-y-hidden" : ""} dangerouslySetInnerHTML={{ __html: html }} />;
}
