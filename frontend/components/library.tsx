"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { AddPaper } from "@/components/add-paper";
import { PaperRow } from "@/components/paper-row";
import { request } from "@/lib/client";
import type { Paper, PaperList } from "@/lib/types";

const ASK_EVERY = 3000; // milliseconds between two questions "is it ready yet?"
const LONG_WAIT = 60_000; // after this, the worker is probably not running

const isWaiting = (paper: Paper) => paper.status === "uploaded" || paper.status === "processing";

export function Library({ first }: { first: PaperList }) {
  const [papers, setPapers] = useState(first.items);
  const [total, setTotal] = useState(first.total);
  const [found, setFound] = useState<string | null>(null); // a paper that was already here when it was added again
  const [slow, setSlow] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const waitingSince = useRef(new Map<string, number>());

  const change = useCallback((id: string, changes: Partial<Paper>) => {
    setPapers((all) => all.map((paper) => (paper.id === id ? { ...paper, ...changes } : paper)));
  }, []);

  const remove = useCallback((id: string) => {
    setPapers((all) => all.filter((paper) => paper.id !== id));
    setTotal((count) => count - 1);
  }, []);

  // Ask about the papers that are not ready, until all of them are.
  const waiting = papers.filter(isWaiting).map((paper) => paper.id).join(",");
  useEffect(() => {
    if (!waiting) return;
    const ids = waiting.split(",");
    let busy = false;
    let stopped = false;

    async function ask() {
      if (busy || document.hidden) return;
      busy = true;
      await Promise.all(
        ids.map(async (id) => {
          const answer = await request<Paper>(`documents/${id}`);
          if (stopped) return;
          if (answer.ok) {
            // Only what the worker changes. The title may just have been changed by hand.
            const { status, page_count, failure_reason } = answer.data;
            change(id, { status, page_count, failure_reason });
            if (status !== "uploaded") waitingSince.current.delete(id);
            else if (!waitingSince.current.has(id)) waitingSince.current.set(id, Date.now());
          } else if (answer.status === 404) remove(id); // deleted in another tab
        }),
      );
      busy = false;
      if (stopped) return;
      setSlow(ids.filter((id) => Date.now() - (waitingSince.current.get(id) ?? Infinity) > LONG_WAIT));
    }

    ask();
    const timer = setInterval(ask, ASK_EVERY);
    document.addEventListener("visibilitychange", ask);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", ask);
    };
  }, [waiting, change, remove]);

  function added(paper: Paper, isNew: boolean) {
    const known = papers.some((other) => other.id === paper.id);
    if (!known) setPapers((all) => [paper, ...all]);
    if (isNew) setTotal((count) => count + 1);
    setFound(isNew ? null : paper.id);
  }

  async function showMore() {
    setError(null);
    const answer = await request<PaperList>(`documents?offset=${papers.length}`);
    if (!answer.ok) return setError(answer.error);
    setPapers((all) => [...all, ...answer.data.items.filter((paper) => !all.some((other) => other.id === paper.id))]);
    setTotal(answer.data.total);
  }

  return (
    <>
      <h1 className="text-3xl">Your papers</h1>
      <AddPaper onAdded={added} />

      {papers.length === 0 ? (
        <p className="mt-10 text-soft">No papers yet. Add your first one above, and it will be ready to ask in a moment.</p>
      ) : (
        <ul className="mt-8 divide-y divide-line rounded-xl border border-line bg-sheet">
          {papers.map((paper) => (
            <PaperRow
              key={paper.id}
              paper={paper}
              isFound={paper.id === found}
              isSlow={paper.status === "uploaded" && slow.includes(paper.id)}
              onChange={change}
              onRemove={remove}
            />
          ))}
        </ul>
      )}

      {papers.length < total && (
        <button className="button-quiet mt-4" onClick={showMore}>
          Show more ({total - papers.length} left)
        </button>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-wrong">{error}</p>}
    </>
  );
}
