"use client";

import { useEffect, useState } from "react";

import type { JobStatus } from "@/lib/types";

const LONG_WAIT = 60_000; // milliseconds in the queue

/** Shown while the worker is busy with something. */
type Props = { status: JobStatus; text: string; lateText?: string };

export function Progress({ status, text, lateText = "Gemini may be busy, or the worker may not be running." }: Props) {
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (status !== "queued") return setLate(false);
    const timer = setTimeout(() => setLate(true), LONG_WAIT);
    return () => clearTimeout(timer);
  }, [status]);
  return (
    <div role="status">
      <p className="text-soft motion-safe:animate-pulse">{status === "queued" ? "Waiting for its turn…" : text}</p>
      {late && <p className="mt-2 text-sm text-soft">This takes longer than usual. {lateText}</p>}
    </div>
  );
}
