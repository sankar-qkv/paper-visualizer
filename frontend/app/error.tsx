"use client";

export default function ErrorPage() {
  return (
    <main className="mx-auto max-w-md px-6 py-24">
      <h1 className="text-3xl">This page could not be loaded</h1>
      <p className="mt-3 text-soft">The PaperMotion server may not be running. Your papers are safe.</p>
      <button className="button mt-6" onClick={() => window.location.reload()}>
        Try again
      </button>
    </main>
  );
}
