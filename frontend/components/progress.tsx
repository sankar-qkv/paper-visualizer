"use client";

import { useEffect, useState } from "react";

import { useMe } from "@/components/me";
import { request } from "@/lib/client";
import type { JobStatus } from "@/lib/types";

const LONG_WAIT = 60_000; // milliseconds in the queue

/** Shown while the worker is busy with something. */
type Props = { status: JobStatus; text: string; lateText?: string };

export function Progress({ status, text, lateText }: Props) {
  const { can_make_videos: hasWorkers } = useMe();
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (status !== "queued") return setLate(false);
    const timer = setTimeout(() => {
      setLate(true);
      if (!hasWorkers) request("work", "POST"); // online: start the waiting work again
    }, LONG_WAIT);
    return () => clearTimeout(timer);
  }, [status, hasWorkers]);
  return (
    <div role="status">
      <p>{status === "queued" ? "Waiting for its turn…" : text}</p>
      <span className="working mt-3" />
      {late && <p className="mt-2 text-sm text-soft">This takes longer than usual. {lateText ?? (hasWorkers ? "Gemini may be busy, or the worker may not be running." : "Gemini may be busy.")}</p>}
    </div>
  );
}
