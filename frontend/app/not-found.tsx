import Link from "next/link";

import { Art } from "@/components/art";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-lg px-6 py-16 md:py-24">
      <Art seed="nothing" kind="waves" part="0 68 640 200" fit="stretch" className="picture mb-9 h-44 w-full rounded-2xl" />
      <h1 className="text-4xl">There is nothing here</h1>
      <p className="mt-3 text-soft">This page does not exist, or the paper was deleted.</p>
      <Link className="button mt-6 inline-block" href="/">
        Go to your papers
      </Link>
    </main>
  );
}
