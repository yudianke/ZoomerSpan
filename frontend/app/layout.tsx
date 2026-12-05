import type { Metadata } from "next";
import "./style.css";
import "katex/dist/katex.min.css";

export const metadata: Metadata = {
  title: "ZoomerSpan — Story Studio",
  description: "Turn educational chapters into illustrated stories.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
