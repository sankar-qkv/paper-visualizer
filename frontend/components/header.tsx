import Link from "next/link";

import { SignOut } from "@/components/sign-out";

/** With a title, the header uses the full width of the window. */
export function Header({ email, title }: { email: string; title?: string }) {
  return (
    <header className="shrink-0 border-b border-line bg-sheet">
      <div className={`flex items-center gap-4 py-3 ${title ? "px-4" : "mx-auto max-w-5xl px-6"}`}>
        <Link href="/" className="font-serif text-xl font-semibold">
          PaperMotion
        </Link>
        {title && <h1 className="min-w-0 flex-1 truncate font-sans text-sm" title={title}>{title}</h1>}
        <span className={`ml-auto truncate text-sm text-soft ${title ? "max-md:hidden" : ""}`}>{email}</span>
        <SignOut />
      </div>
    </header>
  );
}
