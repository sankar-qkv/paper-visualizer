import type { Metadata } from "next";

import { AccountPage } from "@/components/account-page";
import { Header } from "@/components/header";
import { requireUser } from "@/lib/server";

export const metadata: Metadata = { title: "Account" };

export default async function Page() {
  const user = await requireUser();
  return (
    <div className="glow min-h-dvh">
      <Header />
      <main className="mx-auto max-w-232 px-6 pt-6 pb-20 md:pt-10">
        <AccountPage email={user.email} />
      </main>
    </div>
  );
}
