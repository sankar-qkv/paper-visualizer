import { apiIsDown, callApi, fromOurSite, JSON_TYPE, pass, problem, signIn } from "@/lib/server";

export async function POST(request: Request) {
  if (!fromOurSite(request)) return problem(403, "This request came from another website");
  try {
    const details = await request.text();
    const response = await callApi("auth/register", { method: "POST", body: details, headers: JSON_TYPE });
    // A new account is signed in right away.
    return response.ok ? await signIn(details) : pass(response);
  } catch {
    return apiIsDown();
  }
}
