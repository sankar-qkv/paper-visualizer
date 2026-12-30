import { useRef, useState } from "react";

import { request } from "@/lib/client";
import type { JobStatus, Lesson, LessonInfo, LessonList } from "@/lib/types";
import { usePolling } from "@/lib/use-polling";

export const isWaiting = (status: JobStatus | "not_started") => status === "queued" || status === "running";

const sameWords = (text: string) => (text.toLowerCase().match(/[\p{L}\p{N}_]+/gu) ?? []).join(" ");

export type Lessons = ReturnType<typeof useLessons>;

/** The lessons of a paper, and the one that is open. Shared, because the overview can start a lesson too. */
export function useLessons(paperId: string, first: LessonInfo[]) {
  const [list, setList] = useState(first);
  const [open, setOpen] = useState<Lesson | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const openId = useRef<string | null>(null); // so a late answer cannot open a lesson that was closed again

  function show(lesson: Lesson | null) {
    openId.current = lesson?.id ?? null;
    setOpen(lesson);
  }

  /** Returns false if the lesson could not be loaded. */
  async function refreshOpen(): Promise<boolean> {
    const id = openId.current;
    if (!id) return true;
    const answer = await request<Lesson>(`explanations/${id}`);
    if (answer.ok && openId.current === id) setOpen(answer.data);
    return answer.ok;
  }

  usePolling(list.some((lesson) => isWaiting(lesson.status)), async () => {
    const answer = await request<LessonList>(`documents/${paperId}/explanations?limit=100`);
    if (!answer.ok) return;
    // First the open lesson: when nothing in the list is waiting any more, the polling stops.
    if (open && isWaiting(open.status) && !(await refreshOpen())) return;
    setList(answer.data.items);
  });

  /** Runs one request at a time. Returns true if it worked. */
  async function run<T>(path: string, method: string, data: object | undefined, then: (result: T) => void) {
    setBusy(true);
    setError(null);
    const answer = await request<T>(path, method, data);
    setBusy(false);
    if (answer.ok) then(answer.data);
    else setError(answer.error);
    return answer.ok;
  }

  /** The lesson that is ready for this concept. "Self-Attention" and "self attention" are the same. */
  function ready(concept: string) {
    return list.find((lesson) => lesson.status === "succeeded" && sameWords(lesson.concept) === sameWords(concept));
  }

  return {
    ready,
    list,
    open,
    busy,
    error,
    /** Ask for a lesson. If the paper already has it, the API returns that one. */
    start: (concept: string) =>
      run<Lesson>(`documents/${paperId}/explanations`, "POST", { concept }, (lesson) => {
        setList((all) =>
          all.some((one) => one.id === lesson.id)
            ? all.map((one) => (one.id === lesson.id ? lesson : one))
            : [lesson, ...all],
        );
        show(lesson);
      }),
    read: (id: string) => run<Lesson>(`explanations/${id}`, "GET", undefined, show),
    remove: (id: string) =>
      run(`explanations/${id}`, "DELETE", undefined, () => {
        setList((all) => all.filter((one) => one.id !== id));
        show(null);
      }),
    close: () => {
      setError(null);
      show(null);
    },
  };
}
