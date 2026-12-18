import type { Metadata } from "next";

import { SessionProvider } from "@/components/shell/session";
import { ToastProvider } from "@/components/ui/toast";

import "./globals.css";

export const metadata: Metadata = {
  title: "Genome Agent",
  description:
    "Upload a VCF, get a ranked shortlist and a cited report. For research and education only.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full">
      <body className="min-h-full">
        <SessionProvider>
          <ToastProvider>{children}</ToastProvider>
        </SessionProvider>
      </body>
    </html>
  );
}
