// Runs only on the Next.js server, never in the browser. This is the only place that touches the token.
import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import type { User } from "@/lib/types";

const API = process.env.PAPERMOTION_API_URL ?? "http://127.0.0.1:8000";
const COOKIE = "papermotion_session";

/** Online there is no worker, so this website starts the work itself, and there is a demo. Vercel sets VERCEL. */
export const ONLINE = Boolean(process.env.PAPERMOTION_ONLINE ?? process.env.VERCEL);

/** Send a request to FastAPI, with the token of the person who is signed in. */
export async function callApi(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = (await cookies()).get(COOKIE)?.value;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${API}/api/v1/${path}`, { ...init, headers, cache: "no-store", redirect: "manual" });
}

export async function saveToken(token: string, expiresAt: string) {
  (await cookies()).set(COOKIE, token, {
    httpOnly: true, // JavaScript in the page cannot read it
    sameSite: "lax", // other websites cannot use it to send changes
    secure: process.env.NODE_ENV === "production", // only over https, once the site is online
    path: "/",
    expires: new Date(expiresAt),
  });
}

export async function forgetToken() {
  (await cookies()).delete(COOKIE);
}

/** Who is signed in? Asked once per page, even if several parts of the page want to know. */
export const getUser = cache(async (): Promise<User | null> => {
  if (!(await cookies()).has(COOKIE)) return null;
  const response = await callApi("auth/me");
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`The API answered ${response.status}`);
  return response.json();
});

/** Every private page starts with this. */
export async function requireUser(): Promise<User> {
  return (await getUser()) ?? redirect("/login");
}

export function problem(status: number, detail: string): Response {
  return Response.json({ detail }, { status });
}

export const apiIsDown = () => problem(503, "The PaperMotion server does not answer. Try again in a moment.");

/** Changes are accepted only from our own pages. Browsers always say which site a change comes from. */
export function fromOurSite(request: Request): boolean {
  const origin = request.headers.get("origin");
  return origin !== null && URL.canParse(origin) && new URL(origin).host === request.headers.get("host");
}

/** Sign in and keep the token in the cookie. The browser is only told that it worked. */
export async function signIn(details: string): Promise<Response> {
  return keepToken(await callApi("auth/login", { method: "POST", body: details, headers: JSON_TYPE }));
}

export async function openDemo(): Promise<Response> {
  return keepToken(await callApi("auth/demo", { method: "POST" }));
}

async function keepToken(response: Response): Promise<Response> {
  if (!response.ok) return pass(response);
  const { access_token, expires_at } = await response.json();
  await saveToken(access_token, expires_at);
  return new Response(null, { status: 204 });
}

export const JSON_TYPE = { "Content-Type": "application/json" };

const KEEP = [
  "content-type",
  "content-length",
  "content-disposition",
  "content-range", // these two let a video jump to another place
  "accept-ranges",
  "cache-control",
  "x-content-type-options",
];

/** Give an answer from FastAPI to the browser. Files are passed on piece by piece. */
export function pass(response: Response): Response {
  const headers = new Headers();
  for (const name of KEEP) {
    const value = response.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(response.body, { status: response.status, headers });
}
