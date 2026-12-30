"use client";

import { createContext, type ReactNode, useContext } from "react";

import type { User } from "@/lib/types";

const Me = createContext<User | null>(null);

/** Tells every part of a page who is using it, so that it offers only what this person can do. */
export function MeProvider({ user, children }: { user: User; children: ReactNode }) {
  return <Me.Provider value={user}>{children}</Me.Provider>;
}

export function useMe(): User {
  const me = useContext(Me);
  if (!me) throw new Error("This part needs a MeProvider around it");
  return me;
}
