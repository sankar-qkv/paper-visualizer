import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { AuthPage } from "@/components/auth-page";
import { getUser } from "@/lib/server";

export const metadata: Metadata = { title: "Create an account" };

export default async function RegisterPage() {
  if (await getUser()) redirect("/");
  return <AuthPage mode="register" />;
}
