import { SignOut } from "@/components/sign-out";
import { requireUser } from "@/lib/server";

export default async function LibraryPage() {
  const user = await requireUser();
  return (
    <>
      <header className="border-b border-line bg-sheet">
        <div className="mx-auto flex max-w-5xl items-center gap-4 px-6 py-3">
          <span className="font-serif text-xl font-semibold">PaperMotion</span>
          <span className="ml-auto truncate text-sm text-soft">{user.email}</span>
          <SignOut />
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-12">
        <h1 className="text-3xl">Your papers</h1>
        <p className="mt-3 text-soft">Your library comes here in the next step.</p>
      </main>
    </>
  );
}
