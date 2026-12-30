"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { Confirm } from "@/components/confirm";
import { request } from "@/lib/client";
import type { Paper } from "@/lib/types";

const STATUS = {
  uploaded: { text: "Waiting to be read", dot: "bg-soft" },
  processing: { text: "Reading…", dot: "bg-pen motion-safe:animate-pulse" },
  ready: { text: "Ready", dot: "bg-done" },
  failed: { text: "Could not be read", dot: "bg-wrong" },
};

// A fixed style and time zone, so the server and the browser write exactly the same text.
const DATE = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

type Props = {
  paper: Paper;
  isFound: boolean;
  isSlow: boolean;
  onChange: (id: string, changes: Partial<Paper>) => void;
  onRemove: (id: string) => void;
};

export function PaperRow({ paper, isFound, isSlow, onChange, onRemove }: Props) {
  const [renaming, setRenaming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const row = useRef<HTMLLIElement>(null);
  const question = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (isFound) row.current?.scrollIntoView({ block: "center" });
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

  const status = STATUS[paper.status];
  const facts = [
    authors(paper.authors),
    paper.page_count && `${paper.page_count} ${paper.page_count === 1 ? "page" : "pages"}`,
    `Added ${DATE.format(new Date(paper.created_at))}`,
  ].filter(Boolean);

  return (
    <li ref={row} className={`px-5 py-4 ${isFound ? "shadow-[inset_3px_0_0_var(--color-pen)]" : ""}`}>
      {renaming ? (
        <form
          className="flex flex-wrap gap-2"
          onSubmit={rename}
          onKeyDown={(event) => event.key === "Escape" && setRenaming(false)}
        >
          <input
            className="field min-w-0 flex-1 basis-64"
            name="title"
            aria-label="New title"
            defaultValue={paper.title}
            maxLength={300}
            autoFocus
            required
          />
          <button className="button" disabled={busy}>Save</button>
          <button type="button" className="button-quiet" onClick={() => setRenaming(false)}>Cancel</button>
        </form>
      ) : (
        <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
          <div className="min-w-0 flex-1 basis-72">
            <h2 className="text-lg leading-snug wrap-anywhere">
              <Link className="hover:underline hover:underline-offset-4" href={`/papers/${paper.id}`}>
                {paper.title}
              </Link>
            </h2>
            <p className="mt-1 text-sm text-soft">{facts.join(" · ")}</p>
            <p className="mt-2 flex items-center gap-2 text-sm">
              <span aria-hidden className={`size-2 shrink-0 rounded-full ${status.dot}`} />
              {status.text}
              {paper.status === "failed" && paper.failure_reason && `: ${paper.failure_reason}`}
            </p>
            {isSlow && (
              <p className="mt-1 text-sm text-soft">This takes longer than usual. The worker may not be running.</p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {(paper.status === "failed" || isSlow) && (
              <button className="button-quiet" onClick={readAgain} disabled={busy}>Try again</button>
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
          </div>
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-sm text-wrong">{error}</p>}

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

function authors(names: string[]): string {
  return names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
}
