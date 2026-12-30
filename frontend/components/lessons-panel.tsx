"use client";

import { type FormEvent, useRef, useState } from "react";

import { AnimationPart } from "@/components/animation";
import { Confirm } from "@/components/confirm";
import { LessonView } from "@/components/lesson";
import { Progress } from "@/components/progress";
import type { OnShow } from "@/components/sources";
import type { JobStatus } from "@/lib/types";
import { isWaiting, type Lessons } from "@/lib/use-lessons";

const STATUS: Record<JobStatus, string> = {
  queued: "Waiting for its turn…",
  running: "Being written…",
  succeeded: "",
  failed: "Could not be written",
};

export function LessonsPanel({ lessons, onShow }: { lessons: Lessons; onShow: OnShow }) {
  const { list, open, busy, error } = lessons;
  const [concept, setConcept] = useState("");
  const question = useRef<HTMLDialogElement>(null);
  const problem = error && <p role="alert" className="text-wrong">{error}</p>;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await lessons.start(concept.trim())) setConcept("");
  }

  if (open) {
    return (
      <div className="grid grid-cols-1 gap-6 p-5">
        <div className="flex justify-between gap-2">
          <button className="button-quiet" onClick={lessons.close}>All lessons</button>
          <button className="button-quiet" onClick={() => question.current?.showModal()} disabled={busy}>Delete</button>
        </div>
        <h2 className="text-2xl wrap-anywhere">{open.concept}</h2>
        {problem}
        {isWaiting(open.status) && (
          <Progress status={open.status} text="Writing the lesson. This can take a minute…" />
        )}
        {open.status === "failed" && (
          <div>
            <p className="text-wrong">The lesson could not be written. {open.failure_reason}</p>
            <button className="button-quiet mt-3" onClick={() => lessons.start(open.concept)} disabled={busy}>
              Try again
            </button>
          </div>
        )}
        {open.result && (
          <LessonView
            lesson={open.result}
            onShow={onShow}
            animation={<AnimationPart key={open.id} lessonId={open.id} concept={open.concept} />}
          />
        )}
        <Confirm
          dialog={question}
          title={`Delete the lesson “${open.concept}”?`}
          text="Its animation is deleted too. You can ask for the lesson again, but it will be written differently."
          button="Delete lesson"
          onConfirm={() => lessons.remove(open.id)}
        />
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6 p-5">
      <form onSubmit={submit}>
        <label htmlFor="concept" className="font-medium">What should be explained?</label>
        <div className="mt-2 flex gap-2">
          <input
            id="concept"
            className="field min-w-0 flex-1"
            placeholder="A concept from this paper"
            required
            minLength={2}
            maxLength={100}
            value={concept}
            onChange={(event) => setConcept(event.target.value)}
          />
          <button className="button" disabled={busy || concept.trim().length < 2}>Explain</button>
        </div>
      </form>
      {problem}
      {list.length === 0 ? (
        <p className="text-soft">There are no lessons yet. The overview lists concepts that are worth learning.</p>
      ) : (
        <ul className="grid gap-2">
          {list.map((lesson) => (
            <li key={lesson.id}>
              <button
                className="w-full rounded-lg border border-line px-4 py-3 text-left wrap-anywhere hover:border-soft"
                onClick={() => lessons.read(lesson.id)}
                disabled={busy}
              >
                <span className="font-medium">{lesson.concept}</span>
                {STATUS[lesson.status] && (
                  <span className={`block text-sm ${lesson.status === "failed" ? "text-wrong" : "text-soft"}`}>
                    {STATUS[lesson.status]}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
