import type { Metadata } from "next";
import { A11yRoot } from "@/components/a11y";
import { A11Y_BOOT_SCRIPT } from "@/components/a11y/boot";
import Header from "@/components/Header";
import "./globals.css";

export const metadata: Metadata = {
  title: "ZoomerSpan",
  description: "Turn textbooks into adventures. Built for UN SDG 4: Quality Education.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-scroll-behavior="smooth" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: A11Y_BOOT_SCRIPT }} />
      </head>
      <body>
        <a href="#main-content" className="a11y-skip">Skip to main content</a>
        <A11yRoot />
        <Header />
        {children}
      </body>
    </html>
  );
}
