import { apiIsDown, callApi, forgetToken, fromOurSite, pass, problem } from "@/lib/server";

export async function POST(request: Request) {
  if (!fromOurSite(request)) return problem(403, "This request came from another website");
  try {
    // End the session in the database first. Only then is the token really worthless.
    const response = await callApi("auth/logout", { method: "POST" });
    if (!response.ok && response.status !== 401) return pass(response);
  } catch {
    return apiIsDown();
  }
  await forgetToken();
  return new Response(null, { status: 204 });
}
