// Used in the browser. It talks only to our own website, never to FastAPI directly.

export type Answer<T> = { ok: true; status: number; data: T } | { ok: false; status: number; error: string };

/** Ask the API for something. Data can be an object (sent as JSON) or a form with a file. */
export async function request<T>(path: string, method = "GET", data?: object | FormData): Promise<Answer<T>> {
  const isJson = data !== undefined && !(data instanceof FormData);
  let response: Response;
  try {
    response = await fetch(`/api/${path}`, {
      method,
      headers: isJson ? { "Content-Type": "application/json" } : {},
      body: isJson ? JSON.stringify(data) : (data as FormData | undefined),
    });
  } catch {
    return { ok: false, status: 0, error: "The website does not answer. Check your connection and try again." };
  }
  if (response.ok) {
    const text = await response.text().catch(() => "");
    return { ok: true, status: response.status, data: (text ? JSON.parse(text) : null) as T };
  }
  if (response.status === 401 && !path.startsWith("auth/")) window.location.assign("/login"); // the session has ended
  return { ok: false, status: response.status, error: await errorText(response) };
}

/** Send something and return null if it worked, or a sentence that says what went wrong. */
export async function send(path: string, method: string, data?: object): Promise<string | null> {
  const answer = await request(path, method, data);
  return answer.ok ? null : answer.error;
}

async function errorText(response: Response): Promise<string> {
  const detail = await response.json().then((body) => body.detail, () => null);
  if (typeof detail === "string") return detail;
  // FastAPI sends a list when a form is not right.
  if (Array.isArray(detail) && detail[0]?.msg) return `${detail.map((mistake) => mistake.msg).join(". ")}.`;
  return "Something went wrong. Try again.";
}
