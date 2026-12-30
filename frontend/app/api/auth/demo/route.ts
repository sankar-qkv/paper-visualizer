import { apiIsDown, fromOurSite, openDemo, problem } from "@/lib/server";

export async function POST(request: Request) {
  if (!fromOurSite(request)) return problem(403, "This request came from another website");
  try {
    return await openDemo();
  } catch {
    return apiIsDown();
  }
}
