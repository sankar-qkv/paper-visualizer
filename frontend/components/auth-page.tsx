"use client";

import Link from "next/link";
import { type FormEvent, type RefObject, useRef, useState } from "react";

import { MovingLines } from "@/components/moving-lines";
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

export function AuthPage({ mode, hasDemo = false }: { mode: keyof typeof TEXT; hasDemo?: boolean }) {
  const text = TEXT[mode];
  const isNew = mode === "register";
  const sheet = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    enter(await send(`auth/${mode}`, "POST", { email: form.get("email"), password: form.get("password") }));
  }

  async function tryDemo() {
    setBusy(true);
    setError(null);
    enter(await send("auth/demo", "POST"));
  }

  function enter(failed: string | null) {
    if (!failed) {
      window.location.assign("/");
      return;
    }
    setError(failed);
    setBusy(false);
  }

  // Everything fits in one window, without scrolling. In a low window the example is left out, never cut off.
  return (
    <main className="relative isolate flex min-h-dvh flex-col overflow-hidden bg-[radial-gradient(60rem_40rem_at_22%_78%,--alpha(var(--color-glow)/75%),transparent_70%)] md:grid md:grid-cols-[1.45fr_1fr]">
      <MovingLines sheet={sheet} />
      <section className="flex grow flex-col px-5 py-5 md:px-[clamp(1.5rem,5vw,5rem)] md:py-[min(2.5rem,4vh)]">
        <p className="font-serif text-xl font-semibold">PaperMotion</p>
        <div className="my-auto flex flex-col gap-4 pt-4 [@media(max-height:37rem)]:max-md:hidden md:gap-[min(2.25rem,4vh)]">
          <p className="max-w-[21ch] font-serif text-3xl text-balance md:max-w-[13ch] md:text-[clamp(1.9rem,min(4.6vw,7.5vh),4.1rem)] leading-[1.08] font-medium tracking-[-0.015em]">
            Ask a paper. See where it says so.
          </p>
          <Example sheet={sheet} />
        </div>
      </section>

      <section className="relative grid place-items-center px-5 pb-3 md:py-4">
        <div className="w-full max-w-100 rounded-2xl border border-line bg-desk p-5 shadow-[0_30px_80px_rgb(0_0_0/0.35)] md:p-[min(2.25rem,4vh)]">
          <h1 className="text-2xl md:text-3xl">{text.title}</h1>
          {/* method="post": if the page is not ready yet, the password must not end up in the address bar. */}
          <form method="post" className="mt-4 grid gap-3.5 md:mt-5 md:gap-4.5" onSubmit={submit}>
            <label className="grid gap-1.5 text-sm font-medium">
              Email
              <input className="field bg-room text-base font-normal" type="email" name="email" autoComplete="email" required />
            </label>
            <label className="grid gap-1.5 text-sm font-medium">
              Password
              <input
                className="field bg-room text-base font-normal"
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
          {hasDemo && (
            <button className="button-line mt-3 w-full" onClick={tryDemo} disabled={busy}>
              Try the demo, no account needed
            </button>
          )}
          <p className="mt-4 text-sm text-soft">
            {text.other}{" "}
            <Link className="link" href={text.href}>
              {text.link}
            </Link>
          </p>
          {isNew && (
            <p className="mt-2 text-sm text-soft">
              You must be 18 or older. Your questions and papers are sent to Google Gemini.{" "}
              <Link className="link" href="/privacy">What we store</Link>
            </p>
          )}
        </div>
      </section>
    </main>
  );
}

/** Shows what the app does: an answer, its number, and the words in the paper. */
function Example({ sheet }: { sheet: RefObject<HTMLDivElement | null> }) {
  return (
    <>
      <div className="max-w-120 leading-relaxed text-soft max-md:hidden md:text-lg [@media(max-height:40rem)]:hidden">
        <p className="font-medium text-ink">Why are the dot products scaled?</p>
        <p>
          Large values leave softmax with almost no gradient to learn from.{" "}
          <span aria-hidden className="from-paper rounded px-1.5 py-0.5 text-xs font-semibold">1</span>
        </p>
      </div>
      <div
        ref={sheet}
        aria-hidden
        className="max-w-108 rounded-[3px] bg-paper px-5 py-4 font-serif leading-[1.7] text-paper-ink shadow-[0_0_110px_rgb(241_239_232/0.14)] max-md:text-[0.95rem] md:px-7 md:py-6 [@media(max-height:50rem)]:max-md:hidden"
      >
        <p className="mb-2 font-semibold max-md:hidden">Scaled dot-product attention</p>
        <p>
          Two ways of scoring behave alike while the keys stay short. When they get longer,{" "}
          <span className="from-paper pen [animation-delay:0.7s] [animation-duration:1.1s]">
            dot products grow large in magnitude, pushing the softmax function
          </span>{" "}
          to where it barely changes. Dividing each score first keeps training stable.
        </p>
      </div>
    </>
  );
}
