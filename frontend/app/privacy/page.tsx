import type { Metadata } from "next";
import Link from "next/link";

import { ONLINE } from "@/lib/server";

export const metadata: Metadata = { title: "What we store" };

// Open to everyone, so people can read it before they create an account. Keep it true when the app changes.
export default function PrivacyPage() {
  return (
    <main className="mx-auto max-w-2xl px-6 pt-5 pb-20 leading-relaxed">
      <Link href="/" className="font-serif text-xl font-semibold">PaperMotion</Link>
      <h1 className="mt-14 text-4xl">What we store</h1>

      <h2 className="mt-11 text-2xl">{ONLINE ? "With us" : "On our own server"}</h2>
      {ONLINE && (
        <p className="mt-3">
          The website runs at the company Vercel. The database and the papers are at the company Supabase. In the demo,
          questions are not saved, but they do go to Google.
        </p>
      )}
      <ul className="mt-3 list-disc space-y-2 pl-5 marker:text-soft">
        <li>Your email address.</li>
        <li>A scrambled form of your password. Nobody can read the password from it, and neither can we.</li>
        <li>Your papers, and what is made from them: questions and answers, overviews, lessons and animations.</li>
        <li>How much you used today, and wrong tries to sign in. We need this for the limits.</li>
        <li>
          Two cookies in your browser: one keeps you signed in for 7 days, the other remembers for 30 days which paper you
          opened last. There are no cookies for ads or tracking.
        </li>
      </ul>
      <p className="mt-3">Other users cannot see your papers or anything made from them.</p>

      <h2 className="mt-11 text-2xl">What goes to Google</h2>
      <p className="mt-3">
        The AI in this app is Google Gemini. Your questions go there, together with the parts of the paper that fit and the
        last messages of that chat. For a lesson, parts of the paper go there too. For an overview, the whole text of the paper goes there. For an animation, the lesson and pictures of the animation
        do. Your email address and password never do.
      </p>
      <p className="mt-3">
        This app uses the free version of Gemini. <strong>Google may use what it receives to improve its products, and
        people at Google may read it.</strong> So do not add papers that are secret or contain personal information.
      </p>

      <h2 className="mt-11 text-2xl">How long we keep it</h2>
      <p className="mt-3">
        Until you delete it. When you delete a paper, everything made from it goes too. When you delete your account, all
        of the above is deleted. If a part of the app is off at that moment, it is deleted as soon as
        that part works again. We cannot delete what Google has already received.
      </p>
      <p className="mt-8"><Link href="/" className="link">Back to PaperMotion</Link></p>
    </main>
  );
}
