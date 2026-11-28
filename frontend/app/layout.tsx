import type { Metadata } from "next";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";

import { Disclaimer } from "@/components/disclaimer";

import "./globals.css";

export const metadata: Metadata = {
  title: "Genome Agent",
  description: "Upload a VCF, get a ranked shortlist and a cited report. For research and education only.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <header className="border-b">
          <div className="mx-auto w-full max-w-5xl px-6 py-4 text-sm font-semibold">Genome Agent</div>
        </header>
        <div className="mx-auto w-full max-w-5xl flex-1 px-6 py-10">{children}</div>
        <footer className="border-t py-4">
          <Disclaimer />
        </footer>
      </body>
    </html>
  );
}
