"use client";

import { useEffect, useState } from "react";

import { useMe } from "@/components/me";
import { Progress } from "@/components/progress";
import { request } from "@/lib/client";
import type { Animation } from "@/lib/types";
import { isWaiting } from "@/lib/use-lessons";
import { usePolling } from "@/lib/use-polling";

/** The animation of one lesson: make it, wait for it, watch it. */
export function AnimationPart({ lessonId, concept }: { lessonId: string; concept: string }) {
  const { can_make_videos: canMake } = useMe();
  const [animation, setAnimation] = useState<Animation | "none" | null>(null); // null: we do not know yet
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [broken, setBroken] = useState(false);
  const path = `explanations/${lessonId}/animation`;

  async function refresh() {
    const answer = await request<Animation>(path);
    if (answer.ok) setAnimation(answer.data);
    else if (answer.status === 404) setAnimation("none");
    else if (animation === null) setError(answer.error); // while waiting, the next try may work
  }

  useEffect(() => {
    refresh();
  }, [path]);

  const made = animation !== null && animation !== "none" ? animation : null;
  usePolling(made !== null && isWaiting(made.status), refresh);

  async function start() {
    setBusy(true);
    setError(null);
    const answer = await request<Animation>(path, "POST");
    setBusy(false);
    if (answer.ok) setAnimation(answer.data);
    else setError(answer.error);
  }

  // Online, only videos that are ready can be shown.
  if (!canMake && (animation === "none" || made?.status === "failed")) return null;

  return (
    <section aria-label="Animation" className="grid grid-cols-1 gap-3">
      {animation === "none" && (
        <div className="rounded-xl bg-raised p-5">
          <p>See this concept move. Making the video takes a minute, or much longer if an AI has to write a new one.</p>
          <button className="button mt-3" onClick={start} disabled={busy}>Make the animation</button>
        </div>
      )}
      {made && isWaiting(made.status) && (
        <div className="rounded-xl bg-raised p-5">
          <Progress
            status={made.status}
            text="Making the animation. You can go on reading, or close the page and come back."
            lateText="Another animation may be first, Gemini may be busy, or the video worker may not be running."
          />
        </div>
      )}
      {made?.status === "failed" && (
        <div className="rounded-xl bg-raised p-5">
          <p className="text-wrong">The animation could not be made. {made.failure_reason}</p>
          <button className="button-line mt-3" onClick={start} disabled={busy}>Try again</button>
        </div>
      )}
      {made?.status === "succeeded" && (
        <>
          <video
            className="aspect-video w-full rounded-xl bg-video"
            src={`/api/${path}/video`}
            aria-label={`Animation: ${concept}`}
            controls
            playsInline
            preload="metadata"
            onError={() => setBroken(true)}
          />
          {broken && <p role="alert" className="text-wrong">The video could not be loaded. Reload the page to try again.</p>}
          {made.warning && <p className="text-sm font-medium">{made.warning}</p>}
          {made.problems.length > 0 && (
            <div className="text-sm text-soft">
              <p>Small mistakes that our check found in the pictures:</p>
              <ul className="list-disc pl-5">
                {made.problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      {error && <p role="alert" className="text-wrong">{error}</p>}
    </section>
  );
}
