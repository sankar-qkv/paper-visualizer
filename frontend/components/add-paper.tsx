"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { useMe } from "@/components/me";
import { request } from "@/lib/client";
import type { Paper } from "@/lib/types";

// In MB. On the PC the same limit as in FastAPI, which makes the real check. Vercel lets nothing over 4.5 MB in.
const LARGEST = { pc: 50, online: 4 };

type Message = { text: string; isError: boolean };

export function AddPaper({ onAdded }: { onAdded: (paper: Paper, isNew: boolean) => void }) {
  const largest = useMe().can_make_videos ? LARGEST.pc : LARGEST.online;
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
    const mistake = whatIsWrong(file, largest);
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
    <section aria-label="Add a paper" className="mt-6">
      <div className={`field-group flex flex-wrap gap-1.5 ${dragging ? "border-link bg-raised" : ""}`}>
        <form className="contents" onSubmit={addFromArxiv}>
          <input
            className="basis-full sm:flex-1 sm:basis-0"
            name="arxiv_id"
            aria-label="arXiv link or number"
            placeholder="arXiv link or number, like 1706.03762"
            maxLength={200}
            autoComplete="off"
            required
          />
          <button className="button-quiet font-semibold text-ink max-sm:flex-1" disabled={busy !== null}>
            {busy === "arxiv" ? "Importing…" : "Import"}
          </button>
        </form>
        <div className="grid max-sm:flex-1">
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
            className="button cursor-pointer text-center whitespace-nowrap peer-focus-visible:outline-2 peer-focus-visible:outline-offset-3 peer-focus-visible:outline-link peer-disabled:opacity-55"
          >
            {busy === "file" ? "Uploading…" : "Choose a PDF"}
          </label>
        </div>
      </div>
      <p className="mt-2.5 text-sm text-soft">
        {dragging ? "Let go to add this PDF." : <><span className="max-sm:hidden">You can also drop a PDF anywhere on this page. </span>Up to {largest} MB.{largest === LARGEST.online && " Papers from arXiv may be larger."}</>}
      </p>
      <p role="status" className={`text-sm ${message ? "mt-3" : ""} ${message?.isError ? "text-wrong" : ""}`}>
        {message?.text}
      </p>
    </section>
  );
}

function whatIsWrong(file: File, largest: number): string | null {
  if (!file.name.toLowerCase().endsWith(".pdf")) return "Only PDF files can be added.";
  if (file.size === 0) return "This file is empty.";
  const size = file.size / 1024 / 1024;
  if (size > largest) return `This file has ${size.toFixed(1)} MB. The limit is ${largest} MB.`;
  return null;
}
