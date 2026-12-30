import { Header } from "@/components/header";
import { Library } from "@/components/library";
import { callApi, requireUser } from "@/lib/server";
import type { PaperList } from "@/lib/types";

export default async function LibraryPage() {
  const user = await requireUser();
  const response = await callApi("documents");
  if (!response.ok) throw new Error(`The API answered ${response.status}`);
  const papers: PaperList = await response.json();
  return (
    <>
      <Header email={user.email} />
      <main className="mx-auto max-w-5xl px-6 py-10">
        <Library first={papers} />
      </main>
    </>
  );
}
