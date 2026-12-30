import { cookies } from "next/headers";

import { Header } from "@/components/header";
import { Library } from "@/components/library";
import { LAST_PAPER } from "@/lib/last-paper";
import { callApi, requireUser } from "@/lib/server";
import type { PaperList } from "@/lib/types";

export default async function LibraryPage() {
  await requireUser();
  const response = await callApi("documents");
  if (!response.ok) throw new Error(`The API answered ${response.status}`);
  const papers: PaperList = await response.json();
  return (
    <div className="glow min-h-dvh">
      <Header />
      <main className="mx-auto max-w-288 px-6 pt-8 pb-20 md:pt-12">
        <Library first={papers} lastOpened={(await cookies()).get(LAST_PAPER)?.value} />
      </main>
    </div>
  );
}
