import Link from "next/link";
import T from "@/i18n/T";

export default function NotFound() {
  return (
    <main id="main-content" className="wrap my-16 text-center">
      <h1 className="text-4xl font-bold"><T k="notFound.title" /></h1>
      <p className="mt-2 text-muted"><T k="notFound.body" /></p>
      <Link href="/" className="btn btn-primary mt-6 inline-block"><T k="notFound.home" /></Link>
    </main>
  );
}
