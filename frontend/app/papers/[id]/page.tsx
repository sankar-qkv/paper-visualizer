import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache } from "react";

import { Header } from "@/components/header";
import { MeProvider } from "@/components/me";
import { Workspace } from "@/components/workspace";
import { callApi, requireUser } from "@/lib/server";
import type { Analysis, Chat, ChatList, LessonList, Paper } from "@/lib/types";

type Props = { params: Promise<{ id: string }> };

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

async function load<T>(path: string): Promise<T> {
  const response = await callApi(path);
  if (response.status === 404) notFound(); // also when the paper belongs to someone else
  if (!response.ok) throw new Error(`The API answered ${response.status}`);
  return response.json();
}

const loadPaper = cache(async (id: string) => {
  await requireUser();
  if (!ID.test(id)) notFound();
  return load<Paper>(`documents/${id}`);
});

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: (await loadPaper((await params).id)).title };
}

export default async function PaperPage({ params }: Props) {
  const user = await requireUser();
  const paper = await loadPaper((await params).id);
  const [chats, analysis, lessons] = await Promise.all([
    load<ChatList>(`conversations?limit=100&document_id=${paper.id}`),
    load<Analysis>(`documents/${paper.id}/analysis`),
    load<LessonList>(`documents/${paper.id}/explanations?limit=100`),
  ]);
  const latest = chats.items[0] ? await load<Chat>(`conversations/${chats.items[0].id}?limit=200`) : null;
  return (
    <div className="flex h-dvh flex-col">
      <Header title={paper.title} isDemo={user.is_demo} />
      <MeProvider user={user}>
        <Workspace paper={paper} chats={chats.items} latest={latest} analysis={analysis} lessons={lessons.items} />
      </MeProvider>
    </div>
  );
}
