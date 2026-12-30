import { cookies } from "next/headers";

import { Header } from "@/components/header";
import { Library } from "@/components/library";
import { MeProvider } from "@/components/me";
import { LAST_PAPER } from "@/lib/last-paper";
import { callApi, requireUser } from "@/lib/server";
import type { PaperList } from "@/lib/types";

export default async function LibraryPage() {
  const user = await requireUser();
  const response = await callApi("documents");
  if (!response.ok) throw new Error(`The API answered ${response.status}`);
  const papers: PaperList = await response.json();
  return (
    <div className="glow min-h-dvh">
      <Header isDemo={user.is_demo} />
      <main className="mx-auto max-w-288 px-6 pt-8 pb-20 md:pt-12">
        <MeProvider user={user}>
          <Library first={papers} lastOpened={(await cookies()).get(LAST_PAPER)?.value} />
        </MeProvider>
      </main>
    </div>
  );
}
