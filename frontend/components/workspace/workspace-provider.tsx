"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type QueryRequest } from "@/lib/api";
import { describeFailure } from "@/lib/errors";
import { INITIAL_STREAM_STATE, reduceStreamEvent, streamNl2Sql } from "./nl2sql-stream";
import {
  addTurn,
  emptySession,
  previousTurns,
  sessionLanguage,
  updateRunning,
  type Session,
  type Turn
} from "./session";
import { useConnections } from "@/components/connections/connection-provider";

type Draft = Partial<Pick<Session, "tab" | "question" | "sql" | "language">>;

type WorkspaceContextValue = {
  session: Session;
  running: boolean;
  change: (draft: Draft) => void;
  ask: (question: string) => Promise<void>;
  runSql: (sql: string) => Promise<void>;
  stop: () => void;
  newChat: () => void;
};

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

type RunningTurn = { signal: AbortSignal; update: (changes: Partial<Turn>) => void };

async function execute({ signal, update }: RunningTurn, request: QueryRequest) {
  try {
    update({ status: "done", result: await api.runQuery(request, signal) });
  } catch (failure) {
    update({ status: "done", error: describeFailure(failure) });
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { active } = useConnections();
  const connectionId = active?.connection_id ?? null;
  const [session, setSession] = useState(() => emptySession(null));
  const controller = useRef<AbortController | null>(null);
  const lastId = useRef(0);

  if (session.connectionId !== connectionId) setSession(emptySession(connectionId));

  useEffect(() => () => controller.current?.abort(), [connectionId]);

  const change = useCallback((draft: Draft) => setSession((current) => ({ ...current, ...draft })), []);

  const changeTurns = useCallback((update: (turns: Turn[]) => Turn[]) => {
    setSession((current) => ({ ...current, turns: update(current.turns) }));
  }, []);

  const start = useCallback((question: string | null, sql: string | null): RunningTurn => {
    controller.current?.abort();
    controller.current = new AbortController();
    lastId.current += 1;
    const id = lastId.current;
    changeTurns((turns) => addTurn(turns, { id, question, sql }));
    return {
      signal: controller.current.signal,
      update: (changes) => changeTurns((turns) => updateRunning(turns, id, changes))
    };
  }, [changeTurns]);

  const language = sessionLanguage(session);
  const runSql = useCallback(async (sql: string) => {
    if (connectionId === null) return;
    const turn = start(null, sql);
    await execute(turn, { connection_id: connectionId, sql, source: "manual", language });
  }, [connectionId, start, language]);

  const turns = session.turns;
  const ask = useCallback(async (question: string) => {
    if (connectionId === null) return;
    const request = { connection_id: connectionId, question, previous_turns: previousTurns(turns) };
    const turn = start(question, null);
    change({ question: "" });
    let stream = INITIAL_STREAM_STATE;
    try {
      await streamNl2Sql(
        request,
        (event) => {
          stream = reduceStreamEvent(stream, event);
          turn.update({ stream });
        },
        turn.signal
      );
    } catch (failure) {
      turn.update({ status: "done", error: describeFailure(failure) });
      return;
    }
    if (turn.signal.aborted) return;
    const answered = stream.outcome?.language ?? null;
    if (answered) change({ language: answered });
    if (stream.outcome?.kind !== "sql") {
      turn.update({ status: "done" });
      return;
    }
    const { sql, agentRunId } = stream.outcome;
    turn.update({ sql });
    await execute(turn, {
      connection_id: connectionId,
      sql,
      source: "agent",
      question,
      agent_run_id: agentRunId,
      language: answered ?? language
    });
  }, [connectionId, turns, start, change, language]);

  const stop = useCallback(() => {
    controller.current?.abort();
    changeTurns((all) => all.map((turn) => (turn.status === "running" ? { ...turn, status: "stopped" } : turn)));
  }, [changeTurns]);

  const newChat = useCallback(() => {
    controller.current?.abort();
    setSession((current) => ({ ...current, question: "", turns: [] }));
  }, []);

  const running = turns.at(-1)?.status === "running";
  const value = useMemo(
    () => ({ session, running, change, ask, runSql, stop, newChat }),
    [session, running, change, ask, runSql, stop, newChat]
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceContextValue {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return value;
}
