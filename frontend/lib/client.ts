// Used in the browser. It talks only to our own website, never to FastAPI directly.

/** Send something and return null if it worked, or a sentence that says what went wrong. */
export async function send(path: string, method: string, data?: unknown): Promise<string | null> {
  try {
    const response = await fetch(`/api/${path}`, {
      method,
      headers: data === undefined ? {} : { "Content-Type": "application/json" },
      body: data === undefined ? undefined : JSON.stringify(data),
    });
    return response.ok ? null : await errorText(response);
  } catch {
    return "The website does not answer. Check your connection and try again.";
  }
}

export async function errorText(response: Response): Promise<string> {
  const detail = await response.json().then((body) => body.detail, () => null);
  if (typeof detail === "string") return detail;
  // FastAPI sends a list when a form is not right.
  if (Array.isArray(detail) && detail[0]?.msg) return `${detail.map((mistake) => mistake.msg).join(". ")}.`;
  return "Something went wrong. Try again.";
}
