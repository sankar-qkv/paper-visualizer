import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-md px-6 py-24">
      <h1 className="text-3xl">There is nothing here</h1>
      <p className="mt-3 text-soft">This page does not exist, or the paper was deleted.</p>
      <Link className="button mt-6 inline-block" href="/">
        Go to your papers
      </Link>
    </main>
  );
}
