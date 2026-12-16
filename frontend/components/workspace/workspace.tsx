"use client";

import type { OnMount } from "@monaco-editor/react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useEffectEvent, useRef } from "react";
import { api, type Connection } from "@/lib/api";
import type { ErrorText } from "@/lib/errors";
import { useCatalog } from "@/lib/schema-cache";
import { useLoad } from "@/lib/use-load";
import { exampleQuestions, type Tab } from "./session";
import { ConnectionGate } from "@/components/connections/connection-gate";
import { DataPanel } from "./data-panel";
import { QuestionBox, SqlBox } from "./composer";
import { TurnView } from "./turn-view";
import { ErrorCard } from "@/components/ui/ui";
import { useWorkspace } from "./workspace-provider";
import styles from "./workspace.module.css";
import ui from "@/components/ui/ui.module.css";

const TABS: { id: Tab; label: string }[] = [{ id: "ask", label: "Ask" }, { id: "sql", label: "SQL" }];
const COMPOSER_ID = "composer";
const ENDS_WITH_TEXT = /\S$/;

type Editor = Parameters<OnMount>[0];

export function Workspace() {
  return <ConnectionGate>{(connection) => <ActiveWorkspace connection={connection} />}</ConnectionGate>;
}

function ActiveWorkspace({ connection }: { connection: Connection }) {
  const connectionId = connection.connection_id;
  const { session, change, newChat } = useWorkspace();
  const { tab, turns } = session;
  const catalog = useCatalog(connection);
  const semantic = useLoad(String(connectionId), () => api.semantic(connectionId));
  const questionBox = useRef<HTMLTextAreaElement>(null);
  const editor = useRef<Editor | null>(null);
  const latestTurnElement = useRef<HTMLDivElement>(null);
  const latestTurn = turns.at(-1);
  const historyError = useHistoryQuery();
  const examples = exampleQuestions(semantic.data?.example_questions ?? [], catalog.data);

  useEffect(() => {
    latestTurnElement.current?.scrollIntoView({ block: "start" });
  }, [tab, latestTurn?.id, latestTurn?.status]);

  function insert(name: string, schema?: string) {
    if (tab === "sql") {
      const text = schema ? `${schema}.${name}` : name;
      editor.current?.trigger("data", "type", { text });
      editor.current?.focus();
      return;
    }
    const separator = ENDS_WITH_TEXT.test(session.question) ? " " : "";
    change({ question: `${session.question}${separator}${name} ` });
    questionBox.current?.focus();
  }

  function pickExample(question: string) {
    change({ question });
    questionBox.current?.focus();
  }

  return (
    <div className={styles.layout}>
      <h1 className={ui.visuallyHidden}>Workspace</h1>
      <DataPanel key={connectionId} source={catalog} onInsert={insert} />
      <div className={styles.content}>
        <div className={styles.bar}>
          <div className={styles.tabs} role="tablist" aria-label="Input">
            {TABS.map(({ id, label }) => (
              <button
                key={id}
                id={`tab-${id}`}
                role="tab"
                aria-selected={tab === id}
                aria-controls={COMPOSER_ID}
                className={styles.tab}
                onClick={() => change({ tab: id })}
              >
                {label}
              </button>
            ))}
          </div>
          <button className={ui.ghost} disabled={turns.length === 0} onClick={newChat}>New chat</button>
        </div>
        {historyError && <ErrorCard error={historyError} />}
        <section className={styles.thread} aria-label="Conversation">
          {turns.length === 0 ? (
            <EmptyThread tab={tab} name={connection.name} examples={examples} onPick={pickExample} />
          ) : (
            turns.map((turn) => (
              <div key={turn.id} ref={turn === latestTurn ? latestTurnElement : undefined}>
                <TurnView turn={turn} isLatest={turn === latestTurn} />
              </div>
            ))
          )}
        </section>
        <div
          id={COMPOSER_ID}
          role="tabpanel"
          aria-labelledby={`tab-${tab}`}
          className={`${ui.card} ${styles.composer}`}
        >
          {tab === "ask" ? (
            <QuestionBox input={questionBox} />
          ) : (
            <SqlBox onMount={(mounted) => (editor.current = mounted)} />
          )}
        </div>
      </div>
    </div>
  );
}

type EmptyThreadProps = { tab: Tab; name: string; examples: string[]; onPick: (question: string) => void };

function EmptyThread({ tab, name, examples, onPick }: EmptyThreadProps) {
  if (tab === "sql")
    return (
      <div className={styles.empty}>
        <h2 className={styles.emptyTitle}>Write SQL for {name}</h2>
        <p className={styles.emptyText}>
          Only SELECT queries run, and every query is checked before it reaches the database.
        </p>
      </div>
    );
  return (
    <div className={styles.empty}>
      <h2 className={styles.emptyTitle}>Ask about {name}</h2>
      <p className={styles.emptyText}>
        Ask a question in Turkish or English. It becomes a read-only SQL query, and the result comes back as a table, a
        chart and short findings.
      </p>
      {examples.length > 0 && (
        <ul className={`${ui.plainList} ${styles.examples}`} aria-label="Example questions">
          {examples.map((question) => (
            <li key={question}>
              <button className={styles.example} onClick={() => onPick(question)}>{question}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function useHistoryQuery(): ErrorText | null {
  const { change } = useWorkspace();
  const router = useRouter();
  const historyId = useSearchParams().get("history");
  const { data: detail, error } = useLoad(historyId, () => api.historyDetail(Number(historyId)));
  const openInSql = useEffectEvent((sql: string) => {
    change({ tab: "sql", sql });
    router.replace("/workspace");
  });

  useEffect(() => {
    if (detail) openInSql(detail.sql_text);
  }, [detail]);

  return error;
}
