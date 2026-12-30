"use client";

import { Art } from "@/components/art";

export default function ErrorPage() {
  return (
    <main className="mx-auto max-w-lg px-6 py-16 md:py-24">
      <Art seed="error" kind="signal" part="0 30 640 250" className="picture mb-9 h-44 w-full rounded-2xl" />
      <h1 className="text-4xl">This page could not be loaded</h1>
      <p className="mt-3 text-soft">The PaperMotion server may not be running. Your papers are safe.</p>
      <button className="button mt-6" onClick={() => window.location.reload()}>
        Try again
      </button>
    </main>
  );
}
