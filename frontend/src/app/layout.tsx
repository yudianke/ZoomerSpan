import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ZoomerSpan",
  description: "Turn textbooks into adventures. Built for UN SDG 4: Quality Education.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
