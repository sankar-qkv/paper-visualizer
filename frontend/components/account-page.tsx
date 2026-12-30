"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";

import { Art } from "@/components/art";
import { send } from "@/lib/client";

export function AccountPage({ email }: { email: string }) {
  return (
    <>
      <Art seed="account" kind="waves" part="0 68 640 200" fit="stretch" className="mb-6 h-20 w-full md:h-28" />
      <h1 className="text-4xl md:text-[2.6rem]">Account</h1>
      <p className="mt-2 wrap-anywhere text-soft">You are signed in as {email}.</p>
      <div className="mt-9">
        <ChangePassword email={email} />
        <SignOutEverywhere />
        <Section title="What we store">
          <p>
            Other users cannot see your papers and questions. But the app sends them to Google Gemini.{" "}
            <Link href="/privacy" className="link">Read what we store</Link>
          </p>
        </Section>
        <DeleteAccount />
      </div>
    </>
  );
}

function ChangePassword({ email }: { email: string }) {
  const { busy, error, run } = useSend();
  const [done, setDone] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setDone(false);
    if (await run("account/password", { current_password: data.get("current"), new_password: data.get("new") })) {
      form.reset();
      setDone(true);
    }
  }

  return (
    <Section title="Change your password" note="All your other devices are signed out.">
      <form method="post" className="grid gap-4" onSubmit={submit}>
        {/* Hidden, but it tells a password manager which account this is. */}
        <input type="email" name="email" value={email} autoComplete="username" readOnly hidden />
        <Password label="Current password" name="current" autoComplete="current-password" />
        <Password label="New password" name="new" autoComplete="new-password" minLength={12} rule="new-password-rule" />
        <p id="new-password-rule" className="-mt-2 text-sm text-soft">
          At least 12 characters. A few words together work well.
        </p>
        <Problem text={error} />
        <p role="status" className="text-sm text-done empty:hidden">{done && "Your password is changed."}</p>
        <button className="button justify-self-start" disabled={busy}>{busy ? "Changing…" : "Change password"}</button>
      </form>
    </Section>
  );
}

function SignOutEverywhere() {
  const { busy, error, run } = useSend();

  async function signOut() {
    if (await run("account/sign-out-everywhere")) leave();
  }

  return (
    <Section title="Sign out everywhere">
      <p>Useful if you forgot to sign out on another computer. You are signed out here too.</p>
      <Problem text={error} />
      <button className="button-line mt-4" onClick={signOut} disabled={busy}>Sign out everywhere</button>
    </Section>
  );
}

function DeleteAccount() {
  const { busy, error, run } = useSend();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (await run("account/delete", { password: new FormData(event.currentTarget).get("password") })) leave();
  }

  return (
    <Section title="Delete your account" note="This cannot be undone.">
      <p>This deletes your papers, chats, lessons and animations.</p>
      <form method="post" className="mt-4 grid gap-4" onSubmit={submit}>
        <Password label="Your password, to confirm" name="password" autoComplete="current-password" />
        <Problem text={error} />
        <button className="button-danger justify-self-start" disabled={busy}>
          {busy ? "Deleting…" : "Delete my account"}
        </button>
      </form>
    </Section>
  );
}

/** Send one change at a time, and remember what went wrong. */
function useSend() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(path: string, data?: object): Promise<boolean> {
    setBusy(true);
    setError(null);
    const failed = await send(path, "POST", data);
    setError(failed);
    setBusy(false);
    return !failed;
  }

  return { busy, error, run };
}

/** A full reload, so nothing private stays in memory. */
const leave = () => window.location.assign("/login");

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="grid gap-x-12 gap-y-5 border-t border-line py-9 md:grid-cols-[1fr_1.35fr]">
      <div>
        <h2 className="text-xl">{title}</h2>
        {note && <p className="mt-1 text-sm text-soft">{note}</p>}
      </div>
      <div>{children}</div>
    </section>
  );
}

function Problem({ text }: { text: string | null }) {
  return text && <p role="alert" className="text-sm text-wrong">{text}</p>;
}

type PasswordProps = { label: string; name: string; autoComplete: string; minLength?: number; rule?: string };

function Password({ label, name, autoComplete, minLength, rule }: PasswordProps) {
  return (
    <label className="grid gap-1.5 text-sm font-medium">
      {label}
      <input
        className="field text-base font-normal"
        type="password"
        name={name}
        autoComplete={autoComplete}
        minLength={minLength}
        maxLength={128}
        aria-describedby={rule}
        required
      />
    </label>
  );
}
