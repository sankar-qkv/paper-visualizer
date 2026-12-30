"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { ChatPanel } from "@/components/chat-panel";
import { LessonsPanel } from "@/components/lessons-panel";
import { OverviewPanel } from "@/components/overview-panel";
import type { Analysis, Chat, ChatInfo, Citation, LessonInfo, Paper } from "@/lib/types";
import { useLessons } from "@/lib/use-lessons";

// The viewer needs a real browser, so the server does not try to draw it.
const PdfViewer = dynamic(() => import("@/components/pdf-viewer").then((file) => file.PdfViewer), { ssr: false });

/** A quote to show in the PDF. A new object each time, so clicking the same citation twice works. */
export type Target = Pick<Citation, "page_start" | "page_end" | "quote">;

type Tab = "overview" | "lessons" | "chat";
const TABS: Record<Tab, string> = { overview: "Overview", lessons: "Lessons", chat: "Chat" };

type Props = { paper: Paper; chats: ChatInfo[]; latest: Chat | null; analysis: Analysis; lessons: LessonInfo[] };

export function Workspace({ paper, chats, latest, analysis, lessons: firstLessons }: Props) {
  const [target, setTarget] = useState<Target | null>(null);
  const [tab, setTab] = useState<Tab>("overview");
  const [onPaper, setOnPaper] = useState(false); // on a phone, the paper is a tab too
  const lessons = useLessons(paper.id, firstLessons);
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
    setOnPaper(true);
  }

  function choose(name: Tab) {
    setTab(name);
    setOnPaper(false);
  }

  const tabs = Object.entries(TABS) as [Tab, string][];

  return (
    <>
      <div role="group" aria-label="What to show" className="flex shrink-0 border-b border-line bg-sheet md:hidden">
        <TabButton name="Paper" chosen={onPaper} onClick={() => setOnPaper(true)} />
        {tabs.map(([name, label]) => (
          <TabButton key={name} name={label} chosen={!onPaper && tab === name} onClick={() => choose(name)} />
        ))}
      </div>
      <main className="grid min-h-0 flex-1 md:grid-cols-[minmax(0,3fr)_minmax(22rem,2fr)]">
        <section aria-label="Paper" className={`min-h-0 min-w-0 ${onPaper ? "" : "max-md:hidden"}`}>
          <PdfViewer url={`/api/documents/${paper.id}/file`} target={target} />
        </section>
        <section
          aria-label="Learn"
          className={`flex min-h-0 min-w-0 flex-col border-line bg-sheet md:border-l ${onPaper ? "max-md:hidden" : ""}`}
        >
          {paper.status === "ready" ? (
            <>
              <div role="group" aria-label="Learn from this paper" className="flex shrink-0 border-b border-line max-md:hidden">
                {tabs.map(([name, label]) => (
                  <TabButton key={name} name={label} chosen={tab === name} onClick={() => choose(name)} />
                ))}
              </div>
              {/* All three stay on the page, so nothing that was typed or opened gets lost. */}
              <Panel visible={tab === "overview"}>
                <OverviewPanel
                  paperId={paper.id}
                  first={analysis}
                  onShow={show}
                  onExplain={(concept) => {
                    choose("lessons");
                    lessons.start(concept);
                  }}
                />
              </Panel>
              <Panel visible={tab === "lessons"}>
                <LessonsPanel lessons={lessons} onShow={show} />
              </Panel>
              <Panel visible={tab === "chat"}>
                <ChatPanel
                  paperId={paper.id}
                  firstChats={chats}
                  latest={latest}
                  visible={tab === "chat"}
                  onShow={show}
                />
              </Panel>
            </>
          ) : (
            <p role="status" className="p-6 text-soft">
              {waiting
                ? "This paper is still being read. You can learn from it as soon as it is ready."
                : `This paper could not be read, so there is nothing to learn from it here. ${paper.failure_reason ?? ""}`}
            </p>
          )}
        </section>
      </main>
    </>
  );
}

function Panel({ visible, children }: { visible: boolean; children: ReactNode }) {
  return <div className={`min-h-0 flex-1 overflow-y-auto ${visible ? "" : "hidden"}`}>{children}</div>;
}

function TabButton({ name, chosen, onClick }: { name: string; chosen: boolean; onClick: () => void }) {
  return (
    <button
      aria-pressed={chosen}
      onClick={onClick}
      className={`flex-1 border-b-2 py-2.5 text-sm ${chosen ? "border-pen font-medium" : "border-transparent text-soft"}`}
    >
      {name}
    </button>
  );
}
