"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { EMPTY_VALUE } from "@/lib/format";
import { useAgentStatus } from "./agent-status-provider";
import { SCHEMA_STATUS_LABELS, schemaStatus, useConnections } from "@/components/connections/connection-provider";
import styles from "./app-shell.module.css";
import ui from "@/components/ui/ui.module.css";

const NAV_ITEMS = [
  { href: "/workspace", label: "Workspace" },
  { href: "/history", label: "History" },
  { href: "/data-dictionary", label: "Data Dictionary" },
  { href: "/er-diagram", label: "ER Diagram" },
  { href: "/connections", label: "Connections" }
];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { connections, active, schemaStates, engineName, selectConnection } = useConnections();
  const activeSummary =
    active && `${engineName(active.database_type)} · ${SCHEMA_STATUS_LABELS[schemaStatus(active, schemaStates)]}`;

  return (
    <div className={styles.shell}>
      <a href="#main" className={styles.skip}>Skip to content</a>
      <aside className={styles.sidebar}>
        <div className={styles.logo}>SQL Analyst</div>
        {connections.length > 0 && (
          <div className={ui.field}>
            <label className={ui.hint} htmlFor="active-connection">Connection</label>
            <select
              id="active-connection"
              className={ui.input}
              value={active?.connection_id ?? ""}
              onChange={(event) => selectConnection(Number(event.target.value))}
            >
              {connections.map((item) => (
                <option key={item.connection_id} value={item.connection_id}>{item.name}</option>
              ))}
            </select>
            <span role="status" className={ui.hint}>{activeSummary}</span>
          </div>
        )}
        <nav className={styles.nav} aria-label="Main">
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={styles.link}
              aria-current={pathname === item.href ? "page" : undefined}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <ModelStatus />
      </aside>
      <main id="main" tabIndex={-1} className={styles.main}>{children}</main>
    </div>
  );
}

function ModelStatus() {
  const agent = useAgentStatus();
  const state = agent === null ? "Checking…" : agent.available ? "Online" : "Offline";

  return (
    <div className={styles.model} role="status" aria-label="Language model">
      <span className={ui.hint}>Model</span>
      <span className={styles.modelName}>{agent === null ? EMPTY_VALUE : (agent.model ?? "Not configured")}</span>
      <span className={agent?.available ? ui.textOk : styles.offline}>{state}</span>
    </div>
  );
}
