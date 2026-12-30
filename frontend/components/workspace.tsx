"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ChatPanel } from "@/components/chat-panel";
import type { Chat, ChatInfo, Citation, Paper } from "@/lib/types";

// The viewer needs a real browser, so the server does not try to draw it.
const PdfViewer = dynamic(() => import("@/components/pdf-viewer").then((file) => file.PdfViewer), { ssr: false });

/** A quote to show in the PDF. A new object each time, so clicking the same citation twice works. */
export type Target = Pick<Citation, "page_start" | "page_end" | "quote">;

type Props = { paper: Paper; chats: ChatInfo[]; latest: Chat | null };

export function Workspace({ paper, chats, latest }: Props) {
  const [target, setTarget] = useState<Target | null>(null);
  const [side, setSide] = useState<"paper" | "chat">("chat"); // on a phone only one of them fits
  const router = useRouter();

  // Until the paper is ready, ask the server again every few seconds.
  const waiting = paper.status === "uploaded" || paper.status === "processing";
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => !document.hidden && router.refresh(), 3000);
    return () => clearInterval(timer);
  }, [waiting, router]);

  function show({ page_start, page_end, quote }: Citation) {
    setTarget({ page_start, page_end, quote });
    setSide("paper");
  }

  return (
    <>
      <div role="group" aria-label="What to show" className="flex shrink-0 border-b border-line bg-sheet md:hidden">
        {(["paper", "chat"] as const).map((name) => (
          <button
            key={name}
            aria-pressed={side === name}
            onClick={() => setSide(name)}
            className={`flex-1 border-b-2 py-2.5 text-sm ${side === name ? "border-pen font-medium" : "border-transparent text-soft"}`}
          >
            {name === "paper" ? "Paper" : "Chat"}
          </button>
        ))}
      </div>
      <main className="grid min-h-0 flex-1 md:grid-cols-[minmax(0,3fr)_minmax(22rem,2fr)]">
        <section aria-label="Paper" className={`min-h-0 min-w-0 ${side === "paper" ? "" : "max-md:hidden"}`}>
          <PdfViewer url={`/api/documents/${paper.id}/file`} target={target} />
        </section>
        <section
          aria-label="Chat"
          className={`min-h-0 min-w-0 border-line bg-sheet md:border-l ${side === "chat" ? "" : "max-md:hidden"}`}
        >
          {paper.status === "ready" ? (
            <ChatPanel paperId={paper.id} firstChats={chats} latest={latest} onShow={show} />
          ) : (
            <p role="status" className="p-6 text-soft">
              {waiting
                ? "This paper is still being read. You can ask questions as soon as it is ready."
                : `This paper could not be read, so you cannot ask questions about it. ${paper.failure_reason ?? ""}`}
            </p>
          )}
        </section>
      </main>
    </>
  );
}
