import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { AuthPage } from "@/components/auth-page";
import { getUser, ONLINE } from "@/lib/server";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage() {
  const user = await getUser();
  if (user && !user.is_demo) redirect("/"); // somebody in the demo may still sign in
  return <AuthPage mode="login" hasDemo={ONLINE} />;
}
