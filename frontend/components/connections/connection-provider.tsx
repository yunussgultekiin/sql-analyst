"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, type Connection, type DatabaseType } from "@/lib/api";
import { describeFailure, type ErrorText } from "@/lib/errors";
import { plural } from "@/lib/format";
import { forgetSchema } from "@/lib/schema-cache";
import { useLoad } from "@/lib/use-load";

const STORAGE_KEY = "active-connection-id";
const NO_DATABASE_TYPES: DatabaseType[] = [];

type SchemaState = { status: "preparing" } | { status: "ready" } | { status: "failed"; error: ErrorText };
export type SchemaStatus = SchemaState["status"] | "notPrepared" | "outdated";

export const NOT_PREPARED = "Not prepared yet";

export function schemaStatus(connection: Connection, schemaStates: Record<number, SchemaState>): SchemaStatus {
  const state = schemaStates[connection.connection_id];
  if (state) return state.status;
  const { ai_prepared_at: preparedAt, updated_at: updatedAt } = connection;
  if (!preparedAt) return "notPrepared";
  return new Date(preparedAt) >= new Date(updatedAt) ? "ready" : "outdated";
}

export function tableCountText(connection: Connection, status: SchemaStatus): string | null {
  if (status === "preparing") return "Counting tables…";
  return connection.table_count === null ? null : plural(connection.table_count, "table");
}

export const SCHEMA_STATUS_LABELS: Record<SchemaStatus, string> = {
  preparing: "Preparing schema…",
  ready: "Schema prepared",
  notPrepared: NOT_PREPARED,
  outdated: "Needs preparing again",
  failed: "Preparation failed"
};

type ConnectionContextValue = {
  connections: Connection[];
  active: Connection | null;
  loading: boolean;
  error: ErrorText | null;
  schemaStates: Record<number, SchemaState>;
  databaseTypes: DatabaseType[];
  engineName: (code: string) => string;
  selectConnection: (id: number) => void;
  reload: () => Promise<void>;
  prepareAi: (id: number) => Promise<void>;
};

const ConnectionContext = createContext<ConnectionContextValue | null>(null);

function readStoredId(): number | null {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored ? Number(stored) : null;
  } catch {
    return null;
  }
}

function storeId(id: number): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(id));
  } catch {
    return;
  }
}

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ErrorText | null>(null);
  const [schemaStates, setSchemaStates] = useState<Record<number, SchemaState>>({});
  const databaseTypes = useLoad("database-types", api.databaseTypes).data ?? NO_DATABASE_TYPES;

  const applyConnections = useCallback((loaded: Connection[]) => {
    setConnections(loaded);
    setError(null);
    setLoading(false);
    setActiveId((current) => {
      const wanted = current ?? readStoredId();
      return loaded.some((item) => item.connection_id === wanted) ? wanted : (loaded[0]?.connection_id ?? null);
    });
  }, []);

  const applyFailure = useCallback((failure: unknown) => {
    setError(describeFailure(failure));
    setLoading(false);
  }, []);

  const reload = useCallback(
    () => api.connections().then(applyConnections, applyFailure),
    [applyConnections, applyFailure]
  );

  useEffect(() => {
    void reload();
  }, [reload]);

  const engineName = useCallback(
    (code: string) => databaseTypes.find((type) => type.code === code)?.display_name ?? code,
    [databaseTypes]
  );

  const selectConnection = useCallback((id: number) => {
    setActiveId(id);
    storeId(id);
  }, []);

  const prepareAi = useCallback(async (id: number) => {
    const started: SchemaState = { status: "preparing" };
    const finish = (state: SchemaState) =>
      setSchemaStates((current) => (current[id] === started ? { ...current, [id]: state } : current));
    setSchemaStates((current) => ({ ...current, [id]: started }));
    forgetSchema(id);
    try {
      await api.indexConnection(id);
      await reload();
      finish({ status: "ready" });
    } catch (failure) {
      finish({ status: "failed", error: describeFailure(failure) });
    }
  }, [reload]);

  const value = useMemo(
    () => ({
      connections,
      active: connections.find((item) => item.connection_id === activeId) ?? null,
      loading,
      error,
      schemaStates,
      databaseTypes,
      engineName,
      selectConnection,
      reload,
      prepareAi
    }),
    [
      connections,
      activeId,
      loading,
      error,
      schemaStates,
      databaseTypes,
      engineName,
      selectConnection,
      reload,
      prepareAi
    ]
  );

  return <ConnectionContext.Provider value={value}>{children}</ConnectionContext.Provider>;
}

export function useConnections(): ConnectionContextValue {
  const value = useContext(ConnectionContext);
  if (!value) throw new Error("useConnections must be used inside ConnectionProvider");
  return value;
}
