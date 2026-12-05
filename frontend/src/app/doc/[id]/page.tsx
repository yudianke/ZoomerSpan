import WorkPage from "@/components/work/WorkPage";

// These lesson pages depend on the client document provider finishing its load.
export const instant = false;

export default function DocPage() {
  return <WorkPage />;
}
