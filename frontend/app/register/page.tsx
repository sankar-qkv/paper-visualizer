import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { AuthPage } from "@/components/auth-page";
import { getUser } from "@/lib/server";

export const metadata: Metadata = { title: "Create an account" };

export default async function RegisterPage() {
  const user = await getUser();
  if (user && !user.is_demo) redirect("/"); // somebody in the demo may still sign in
  return <AuthPage mode="register" />;
}
