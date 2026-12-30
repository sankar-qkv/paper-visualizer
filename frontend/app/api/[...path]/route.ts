// Passes requests from the browser to FastAPI and adds the token from the cookie.
import { after } from "next/server";

import { isGeminiForbidden } from "@/lib/gemini-rules";
import { apiIsDown, callApi, forgetToken, fromOurSite, ONLINE, pass, problem } from "@/lib/server";

export const maxDuration = 300; // seconds. Online, the work that follows a change may take this long.

// A change at one of these addresses leaves a job behind.
const LEAVES_WORK = ["documents", "arxiv", "process", "analysis", "explanations"];

async function forward(request: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  // Our addresses contain only words and ids. Anything else, such as a hidden "/" or "..", is a trick to get elsewhere.
  // Sign-in has its own routes, so that the token never gets to the browser.
  if (!path.every((part) => /^[\w-]+$/.test(part)) || path[0].toLowerCase() === "auth") {
    return problem(404, "Not found");
  }
  const changes = request.method !== "GET";
  if (changes && !fromOurSite(request)) return problem(403, "This request came from another website");
  if (isGeminiForbidden(request.method, path, request.headers.get("x-vercel-ip-country"))) {
    return problem(451, "Google does not allow this free version of its AI in your country. You can still read everything that is ready.");
  }

  const headers = new Headers();
  for (const name of ["content-type", "content-length", "range"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const init: RequestInit & { duplex?: "half" } = { method: request.method, headers, signal: request.signal };
  if (changes && request.body) {
    init.body = request.body; // passed on piece by piece, so a large PDF is never held in memory
    init.duplex = "half";
  }
  try {
    const address = path.join("/") + new URL(request.url).search;
    const response = await callApi(address, init);
    if (response.status === 401) await forgetToken();
    if (ONLINE && request.method === "POST" && response.ok && LEAVES_WORK.includes(path[path.length - 1])) {
      // The visitor already has the answer. If this fails, the page or the daily run starts the work again.
      after(() => callApi("work", { method: "POST" }).then((done) => done.text()).catch(() => {}));
    }
    return pass(response);
  } catch {
    return apiIsDown();
  }
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST };
