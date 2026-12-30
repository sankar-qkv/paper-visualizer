// Google does not allow the free version of Gemini for apps that serve people in these countries:
// the European Economic Area, Switzerland and the United Kingdom. They can still use everything else.
const NOT_IN = new Set(
  ("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE " + "IS LI NO CH GB").split(" "),
);

const USES_GEMINI = ["ask", "messages", "analysis", "explanations", "animation"];

/** Must this request be refused, because it would send something to Gemini from one of those countries? */
export function isGeminiForbidden(method: string, path: string[], country: string | null): boolean {
  return method === "POST" && country !== null && NOT_IN.has(country) && USES_GEMINI.includes(path[path.length - 1]);
}
