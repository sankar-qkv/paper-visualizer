"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { send } from "@/lib/client";

const TEXT = {
  login: {
    title: "Sign in",
    button: "Sign in",
    busy: "Signing in…",
    other: "New here?",
    link: "Create an account",
    href: "/register",
  },
  register: {
    title: "Create an account",
    button: "Create account",
    busy: "Creating your account…",
    other: "Already have an account?",
    link: "Sign in",
    href: "/login",
  },
};

export function AuthPage({ mode }: { mode: keyof typeof TEXT }) {
  const text = TEXT[mode];
  const isNew = mode === "register";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    const failed = await send(`auth/${mode}`, "POST", { email: form.get("email"), password: form.get("password") });
    if (!failed) {
      window.location.assign("/");
      return;
    }
    setError(failed);
    setBusy(false);
  }

  return (
    <main className="mx-auto grid min-h-dvh max-w-5xl items-center gap-12 px-6 py-12 md:grid-cols-[1.2fr_1fr]">
      <section>
        <p className="font-serif text-xl font-semibold">PaperMotion</p>
        <p className="mt-8 max-w-md font-serif text-3xl leading-snug md:text-4xl md:leading-snug">
          Ask a paper anything. <span className="from-paper">What it really says is highlighted</span>, so you can check
          it yourself.
        </p>
      </section>

      <section className="rounded-xl border border-line bg-sheet p-6 md:p-8">
        <h1 className="text-2xl">{text.title}</h1>
        {/* method="post": if the page is not ready yet, the password must not end up in the address bar. */}
        <form method="post" className="mt-6 grid gap-4" onSubmit={submit}>
          <label className="grid gap-1.5 text-sm font-medium">
            Email
            <input className="field" type="email" name="email" autoComplete="email" required />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Password
            <input
              className="field"
              type="password"
              name="password"
              autoComplete={isNew ? "new-password" : "current-password"}
              minLength={isNew ? 12 : undefined}
              maxLength={128}
              aria-describedby={isNew ? "password-rule" : undefined}
              required
            />
          </label>
          {isNew && (
            <p id="password-rule" className="-mt-2 text-sm text-soft">
              At least 12 characters. A few words together work well.
            </p>
          )}
          {error && (
            <p role="alert" className="text-sm text-wrong">
              {error}
            </p>
          )}
          <button className="button" disabled={busy}>
            {busy ? text.busy : text.button}
          </button>
        </form>
        <p className="mt-6 text-sm text-soft">
          {text.other}{" "}
          <Link className="font-medium text-pen underline underline-offset-2" href={text.href}>
            {text.link}
          </Link>
        </p>
      </section>
    </main>
  );
}
