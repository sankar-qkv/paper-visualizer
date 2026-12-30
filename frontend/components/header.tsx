import Link from "next/link";

import { SignOut } from "@/components/sign-out";

export function Header({ title, isDemo = false }: { title?: string; isDemo?: boolean }) {
  return (
    <header className="flex h-15 shrink-0 items-center gap-5 px-4 md:px-6">
      <Link href="/" className="font-serif text-xl font-semibold">
        PaperMotion
      </Link>
      {title && (
        <h1 className="min-w-0 flex-1 truncate font-sans text-sm tracking-normal text-soft max-md:sr-only" title={title}>
          {title}
        </h1>
      )}
      <nav aria-label="Your account" className="ml-auto flex shrink-0 items-center gap-1">
        {isDemo ? (
          <Link href="/register" className="button-quiet text-ink">Create an account</Link>
        ) : (
          <Link href="/account" className="button-quiet">Account</Link>
        )}
        <SignOut label={isDemo ? "Leave" : "Sign out"} />
      </nav>
    </header>
  );
}
