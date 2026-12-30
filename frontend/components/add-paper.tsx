"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { request } from "@/lib/client";
import type { Paper } from "@/lib/types";

const LARGEST = 50 * 1024 * 1024; // the same limit as in FastAPI, which makes the real check

type Message = { text: string; isError: boolean };

export function AddPaper({ onAdded }: { onAdded: (paper: Paper, isNew: boolean) => void }) {
  const [busy, setBusy] = useState<"file" | "arxiv" | null>(null);
  const [message, setMessage] = useState<Message | null>(null);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function add(kind: "file" | "arxiv", path: string, data: object | FormData): Promise<boolean> {
    setBusy(kind);
    setMessage(null);
    const answer = await request<Paper>(path, "POST", data);
    setBusy(null);
    if (!answer.ok) {
      setMessage({ text: answer.error, isError: true });
      return false;
    }
    const isNew = answer.status === 201;
    setMessage({ text: `${isNew ? "Added" : "You already have"} “${answer.data.title}”.`, isError: false });
    onAdded(answer.data, isNew);
    return true;
  }

  async function addFile(file: File | undefined) {
    if (!file || busy) return;
    const mistake = whatIsWrong(file);
    if (mistake) return setMessage({ text: mistake, isError: true });
    const form = new FormData();
    form.set("file", file);
    await add("file", "documents", form);
    if (input.current) input.current.value = ""; // so the same file can be chosen again
  }

  async function addFromArxiv(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const added = await add("arxiv", "papers/arxiv", { arxiv_id: new FormData(form).get("arxiv_id") });
    if (added) form.reset();
  }

  // A PDF may be dropped anywhere. Without this, the browser would leave the page and open the file.
  const latestAddFile = useRef(addFile);
  useEffect(() => {
    latestAddFile.current = addFile;
  });
  const hasFile = useCallback((event: DragEvent) => event.dataTransfer?.types.includes("Files") ?? false, []);
  useEffect(() => {
    const over = (event: DragEvent) => {
      if (!hasFile(event)) return;
      event.preventDefault();
      setDragging(true);
    };
    const leave = (event: DragEvent) => {
      if (event.relatedTarget === null) setDragging(false);
    };
    const drop = (event: DragEvent) => {
      if (!hasFile(event)) return;
      event.preventDefault();
      setDragging(false);
      latestAddFile.current(event.dataTransfer?.files[0]);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", drop);
    };
  }, [hasFile]);

  return (
    <section
      aria-label="Add a paper"
      className={`mt-6 rounded-xl border-2 border-dashed p-5 ${dragging ? "border-pen bg-sheet" : "border-line"}`}
    >
      <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
        <div className="flex items-center gap-3">
          <input
            ref={input}
            id="pdf"
            type="file"
            accept="application/pdf,.pdf"
            className="peer sr-only"
            disabled={busy !== null}
            onChange={(event) => addFile(event.target.files?.[0])}
          />
          <label
            htmlFor="pdf"
            className="button shrink-0 cursor-pointer whitespace-nowrap peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-pen peer-disabled:opacity-60"
          >
            {busy === "file" ? "Uploading…" : "Choose a PDF"}
          </label>
          <span className="text-sm text-soft">
            <span className="max-sm:hidden">or drop it here, </span>up to 50 MB
          </span>
        </div>
        <form className="flex min-w-64 flex-1 gap-2" onSubmit={addFromArxiv}>
          <input
            className="field min-w-0 flex-1"
            name="arxiv_id"
            aria-label="arXiv link or number"
            placeholder="arXiv link or number, like 1706.03762"
            maxLength={200}
            autoComplete="off"
            required
          />
          <button className="button-quiet shrink-0" disabled={busy !== null}>
            {busy === "arxiv" ? "Importing…" : "Import"}
          </button>
        </form>
      </div>
      <p role="status" className={`text-sm ${message ? "mt-4" : ""} ${message?.isError ? "text-wrong" : "text-soft"}`}>
        {message?.text}
      </p>
    </section>
  );
}

function whatIsWrong(file: File): string | null {
  if (!file.name.toLowerCase().endsWith(".pdf")) return "Only PDF files can be added.";
  if (file.size === 0) return "This file is empty.";
  if (file.size > LARGEST) return `This file has ${Math.ceil(file.size / 1024 / 1024)} MB. The limit is 50 MB.`;
  return null;
}
