import { Suspense } from "react";
import { ErDiagramView } from "@/components/er-diagram/er-diagram-view";

export default function ErDiagramPage() {
  return <Suspense><ErDiagramView /></Suspense>;
}
