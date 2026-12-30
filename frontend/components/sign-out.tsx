"use client";

import { useState } from "react";

import { send } from "@/lib/client";

export function SignOut() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function signOut() {
    setBusy(true);
    const failed = await send("auth/logout", "POST");
    if (!failed) {
      window.location.assign("/login"); // a full reload, so nothing private stays in memory
      return;
    }
    setError(failed);
    setBusy(false);
  }

  return (
    <>
      {error && <span role="alert" className="text-sm text-wrong">{error}</span>}
      <button className="button-quiet shrink-0" onClick={signOut} disabled={busy}>
        Sign out
      </button>
    </>
  );
}
