"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { Connection } from "@/lib/api";
import { ErrorCard } from "@/components/ui/ui";
import { useConnections } from "./connection-provider";
import ui from "@/components/ui/ui.module.css";

type Props = { children: (connection: Connection) => ReactNode };

export function ConnectionGate({ children }: Props) {
  const { active, loading, error, reload } = useConnections();
  if (active) return children(active);
  if (loading) return <span className={ui.hint}>Loading connections…</span>;
  if (error) return <ErrorCard error={error} onRetry={() => void reload()} />;
  return <div className={ui.note}><Link href="/connections">Add a connection</Link> to start.</div>;
}
