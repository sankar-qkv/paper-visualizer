"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { Art } from "@/components/art";
import { Confirm } from "@/components/confirm";
import { useMe } from "@/components/me";
import { request } from "@/lib/client";
import type { Paper } from "@/lib/types";

// A fixed style and time zone, so the server and the browser write exactly the same text.
const DATE = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

type Props = {
  paper: Paper;
  large?: string; // the line above the title, if this paper is shown large
  isFound: boolean;
  isSlow: boolean;
  onChange: (id: string, changes: Partial<Paper>) => void;
  onRemove: (id: string) => void;
};

export function PaperCard({ paper, large, isFound, isSlow, onChange, onRemove }: Props) {
  const { is_demo: isDemo } = useMe();
  const [renaming, setRenaming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const card = useRef<HTMLLIElement>(null);
  const question = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (isFound) card.current?.scrollIntoView({ block: "center" });
  }, [isFound]);

  /** Do one thing at a time, and show what went wrong next to this paper. */
  async function run<T>(path: string, method: string, data?: object) {
    setBusy(true);
    setError(null);
    const answer = await request<T>(path, method, data);
    setBusy(false);
    if (!answer.ok) setError(answer.error);
    return answer;
  }

  async function rename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const title = new FormData(event.currentTarget).get("title");
    const answer = await run<Paper>(`documents/${paper.id}`, "PATCH", { title });
    if (!answer.ok) return;
    onChange(paper.id, { title: answer.data.title });
    setRenaming(false);
  }

  async function readAgain() {
    const answer = await run<Paper>(`documents/${paper.id}/process`, "POST");
    if (answer.ok) onChange(paper.id, { status: answer.data.status, failure_reason: null });
  }

  async function remove() {
    const answer = await run(`documents/${paper.id}`, "DELETE");
    if (answer.ok || answer.status === 404) onRemove(paper.id);
  }

  const facts = [
    paper.page_count && `${paper.page_count} ${paper.page_count === 1 ? "page" : "pages"}`,
    `added ${DATE.format(new Date(paper.created_at))}`,
  ].filter(Boolean).join(", ");
  const address = `/papers/${paper.id}`;
  const isReady = paper.status === "ready";

  return (
    <li
      ref={card}
      className={`art-again min-w-0 rounded-2xl ${isFound ? "outline-2 outline-offset-6 outline-link" : ""} ${
        large ? "col-span-full grid overflow-hidden bg-desk md:grid-cols-[1fr_1.25fr]" : "flex flex-col"
      }`}
    >
      {/* The title is the real link. This one only makes the drawing clickable too. */}
      <Link href={address} tabIndex={-1} aria-hidden className={large ? "md:order-last" : ""}>
        <Art
          seed={paper.id}
          className={`w-full ${large ? "picture-fading" : "picture"} ${isReady ? "" : "opacity-55"} ${large ? "h-44 md:h-full md:min-h-76" : "aspect-video rounded-xl"}`}
        />
      </Link>

      <div className={`flex min-w-0 flex-1 flex-col ${large ? "justify-center p-6 md:p-9" : "pt-3.5"}`}>
        {large && <p className="mb-1.5 text-sm text-soft">{large}</p>}
        {renaming ? (
          <form
            className="flex flex-wrap gap-2"
            onSubmit={rename}
            onKeyDown={(event) => event.key === "Escape" && setRenaming(false)}
          >
            <input
              className="field"
              name="title"
              aria-label="New title"
              defaultValue={paper.title}
              maxLength={300}
              autoFocus
              required
            />
            <button className="button px-4 py-2 text-sm" disabled={busy}>Save</button>
            <button type="button" className="button-quiet" onClick={() => setRenaming(false)}>Cancel</button>
          </form>
        ) : (
          <>
            <h2 className={`leading-tight wrap-anywhere ${large ? "text-2xl md:text-[2.1rem]" : "text-xl"}`}>
              <Link className="decoration-1 underline-offset-4 hover:underline" href={address}>{paper.title}</Link>
            </h2>
            <p className={`mt-2 text-soft ${large ? "" : "text-sm"}`}>{authors(paper.authors)}</p>
            <p className="text-sm text-soft first-letter:uppercase">{facts}</p>
            {isSlow && (
              <p className="mt-2 text-sm text-soft">This takes longer than usual. The worker may not be running.</p>
            )}
            {large && isReady && (
              <Link className="button mt-5 self-start" href={address}>Open the paper</Link>
            )}
            <div className={`flex flex-wrap items-center justify-between gap-x-4 gap-y-1 ${large ? "mt-5" : "mt-auto pt-2"}`}>
              <Status paper={paper} />
              {!isDemo && <div className="-mr-3 ml-auto flex">
                {(paper.status === "failed" || isSlow) && (
                  <button className="button-quiet text-ink" onClick={readAgain} disabled={busy}>Try again</button>
                )}
                <button
                  className="button-quiet"
                  aria-label={`Rename ${paper.title}`}
                  onClick={() => setRenaming(true)}
                  disabled={busy}
                >
                  Rename
                </button>
                <button
                  className="button-quiet"
                  aria-label={`Delete ${paper.title}`}
                  onClick={() => question.current?.showModal()}
                  disabled={busy}
                >
                  Delete
                </button>
              </div>}
            </div>
          </>
        )}
        {error && <p role="alert" className="mt-2 text-sm text-wrong">{error}</p>}
      </div>

      <Confirm
        dialog={question}
        title={`Delete “${paper.title}”?`}
        text="Its chats, lessons and animations are deleted too. This cannot be undone."
        button="Delete paper"
        onConfirm={remove}
      />
    </li>
  );
}

function Status({ paper }: { paper: Paper }) {
  if (paper.status === "failed") {
    return <p className="text-sm text-wrong">Could not be read{paper.failure_reason && `: ${paper.failure_reason}`}</p>;
  }
  if (paper.status === "ready") {
    return (
      <p className="flex items-center gap-2 text-sm">
        <svg aria-hidden width="14" height="14" viewBox="0 0 14 14" className="fill-none stroke-done stroke-2">
          <path d="m2 7.5 3.2 3.2L12 3.5" />
        </svg>
        Ready
      </p>
    );
  }
  return (
    <div className="min-w-28 flex-1 text-sm">
      <p>{paper.status === "processing" ? "Reading…" : "Waiting to be read"}</p>
      <span className="working mt-1.5" />
    </div>
  );
}

function authors(names: string[]): string {
  return names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
}
