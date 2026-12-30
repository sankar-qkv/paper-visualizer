"use client";

import { type FormEvent, useRef, useState } from "react";

import { Art } from "@/components/art";
import { AnimationPart } from "@/components/animation";
import { Confirm } from "@/components/confirm";
import { LessonView } from "@/components/lesson";
import { useMe } from "@/components/me";
import { Progress } from "@/components/progress";
import type { OnShow } from "@/components/sources";
import { kindFor } from "@/lib/art";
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
  const { is_demo: isDemo } = useMe();
  const [concept, setConcept] = useState("");
  const question = useRef<HTMLDialogElement>(null);
  const problem = error && <p role="alert" className="text-wrong">{error}</p>;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await lessons.start(concept.trim())) setConcept("");
  }

  if (open) {
    return (
      <div className="grid grid-cols-1 gap-6 px-6 pt-3 pb-10">
        <div className="-mx-3 -mb-3 flex justify-between gap-2">
          <button className="button-quiet" onClick={lessons.close}>All lessons</button>
          {!isDemo && (
            <button className="button-quiet" onClick={() => question.current?.showModal()} disabled={busy}>Delete</button>
          )}
        </div>
        <h2 className="text-3xl leading-tight wrap-anywhere">{open.concept}</h2>
        {problem}
        {isWaiting(open.status) && (
          <Progress status={open.status} text="Writing the lesson. This can take a minute…" />
        )}
        {open.status === "failed" && (
          <div>
            <p className="text-wrong">The lesson could not be written. {open.failure_reason}</p>
            <button className="button-line mt-3" onClick={() => lessons.start(open.concept)} disabled={busy}>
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
    <div className="grid grid-cols-1 gap-6 px-6 pt-5 pb-10">
      {!isDemo && <form onSubmit={submit}>
        <label htmlFor="concept" className="font-serif text-2xl font-medium">What should be explained?</label>
        <div className="field-group mt-3 flex gap-1.5 bg-room">
          <input
            id="concept"
            className="flex-1"
            placeholder="A concept from this paper"
            required
            minLength={2}
            maxLength={100}
            value={concept}
            onChange={(event) => setConcept(event.target.value)}
          />
          <button className="button" disabled={busy || concept.trim().length < 2}>Explain</button>
        </div>
      </form>}
      {problem}
      {list.length === 0 ? (
        <>
          <Art seed="no lessons" kind="valley" part="0 40 640 270" className="picture h-44 w-full rounded-xl" />
          <p className="text-soft">There are no lessons yet. The overview lists concepts that are worth learning.</p>
        </>
      ) : (
        <ul className="-mx-3 grid gap-1">
          {list.map((lesson) => (
            <li key={lesson.id}>
              <button
                className="flex w-full items-center gap-4 rounded-xl p-3 text-left wrap-anywhere transition-colors hover:bg-raised"
                onClick={() => lessons.read(lesson.id)}
                disabled={busy}
              >
                <Art
                  seed={lesson.concept}
                  kind={kindFor(lesson.concept) ?? undefined}
                  className="art-small h-13 w-20 shrink-0 rounded-lg bg-raised"
                />
                <span className="min-w-0">
                  <span className="font-medium">{lesson.concept}</span>
                  {STATUS[lesson.status] && (
                    <span className={`block text-sm ${lesson.status === "failed" ? "text-wrong" : "text-soft"}`}>
                      {STATUS[lesson.status]}
                    </span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
