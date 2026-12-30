import type { Metadata, Viewport } from "next";
import { Hanken_Grotesk, STIX_Two_Text } from "next/font/google";
import type { ReactNode } from "react";

import "./globals.css";

// Next.js downloads these when it builds the website and serves them itself, so visitors never contact Google for them.
const sans = Hanken_Grotesk({ subsets: ["latin"], variable: "--font-hanken" });
const serif = STIX_Two_Text({ subsets: ["latin"], variable: "--font-stix" });

export const metadata: Metadata = {
  title: { default: "PaperMotion", template: "%s · PaperMotion" },
  description: "Read a research paper, ask it questions, and watch its ideas move.",
};

export const viewport: Viewport = { themeColor: "#1c1122" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${serif.variable}`}>
      <body>{children}</body>
    </html>
  );
}
