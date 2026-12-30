"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { AddPaper } from "@/components/add-paper";
import { Art } from "@/components/art";
import { useMe } from "@/components/me";
import { PaperCard } from "@/components/paper-card";
import { request } from "@/lib/client";
import type { Paper, PaperList } from "@/lib/types";

const ASK_EVERY = 3000; // milliseconds between two questions "is it ready yet?"
const LONG_WAIT = 60_000; // after this, the worker is probably not running

const isWaiting = (paper: Paper) => paper.status === "uploaded" || paper.status === "processing";

export function Library({ first, lastOpened }: { first: PaperList; lastOpened?: string }) {
  const [papers, setPapers] = useState(first.items);
  const [total, setTotal] = useState(first.total);
  const [found, setFound] = useState<string | null>(null); // a paper that was already here when it was added again
  const [slow, setSlow] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const me = useMe();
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

  // The paper to go on with comes first, and is shown large.
  const large = papers.find((paper) => paper.id === lastOpened) ?? papers[0];
  const inOrder = large ? [large, ...papers.filter((paper) => paper !== large)] : [];

  return (
    <>
      <h1 className="text-4xl md:text-[2.6rem]">{me.is_demo ? "Papers in the demo" : "Your papers"}</h1>
      {me.is_demo ? (
        <p className="mt-5 max-w-[62ch] text-soft">
          Open a paper to see its overview, lessons and videos, or ask it a question.{" "}
          <Link className="link" href="/register">Create a free account</Link> to add your own papers.
          <span className="mt-2 block text-sm">
            The papers belong to their authors, who share them under the license{" "}
            <a className="link" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. The overviews, lessons and
            videos were made by an AI.
          </span>
        </p>
      ) : (
        <AddPaper onAdded={added} />
      )}

      {papers.length === 0 ? (
        <div className="mt-10 overflow-hidden rounded-2xl bg-desk">
          <Art seed="empty library" kind="arcs" part="0 30 640 270" fit="contain" className="picture h-52 w-full md:h-64" />
          <p className="p-6 text-soft md:p-8">
            {me.is_demo
              ? "The demo has no papers yet."
              : "No papers yet. Add your first one above, and it will be ready to ask in a moment."}
          </p>
        </div>
      ) : (
        <ul className="mt-10 grid gap-x-6 gap-y-9 sm:grid-cols-2 lg:grid-cols-3">
          {inOrder.map((paper) => (
            <PaperCard
              key={paper.id}
              paper={paper}
              large={paper === large ? (paper.id === lastOpened ? "Continue reading" : (me.is_demo ? "Start here" : "Your newest paper")) : undefined}
              isFound={paper.id === found}
              isSlow={paper.status === "uploaded" && slow.includes(paper.id)}
              onChange={change}
              onRemove={remove}
            />
          ))}
        </ul>
      )}

      {papers.length < total && (
        <button className="button-line mt-9" onClick={showMore}>
          Show more ({total - papers.length} left)
        </button>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-wrong">{error}</p>}
    </>
  );
}
