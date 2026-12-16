import type { Catalog, CatalogTable, Language, Nl2SqlRequest, QueryRun } from "@/lib/api";
import type { ErrorText } from "@/lib/errors";
import { STATUS_LABELS, oneLine, plural } from "@/lib/format";
import { INITIAL_STREAM_STATE, type StreamState } from "./nl2sql-stream";

const MAX_TURNS = 20;
const MAX_PREVIOUS_TURNS = 3;
const EXAMPLE_COUNT = 3;
const TOP_COUNT = 10;
const MAX_PARENT_ROWS = 1000;
const TIME_TYPE = /date|timestamp/i;
const NAME_SEPARATOR = /[_\s]+/;
const ES_ENDING = /(x|z|ch|sh)$/;
const CONSONANT_Y_ENDING = /[^aeiou]y$/;
const DEFAULT_LANGUAGE: Language = "en";

const STEP_LABELS: Record<string, string> = {
  retrieve: "Finding tables",
  generate: "Writing SQL",
  explain: "Checking SQL"
};
export const RUN_LABEL = "Running the query";

export type Tab = "ask" | "sql";

export type Turn = {
  id: number;
  question: string | null;
  sql: string | null;
  status: "running" | "done" | "stopped";
  startedAt: number;
  stream: StreamState;
  result: QueryRun | null;
  error: ErrorText | null;
};

export type Session = {
  connectionId: number | null;
  tab: Tab;
  question: string;
  sql: string;
  language: Language | null;
  turns: Turn[];
};

export function emptySession(connectionId: number | null): Session {
  return { connectionId, tab: "ask", question: "", sql: "", language: null, turns: [] };
}

export function sessionLanguage(session: Pick<Session, "language">): Language {
  return session.language ?? DEFAULT_LANGUAGE;
}

export function turnTitle(turn: Pick<Turn, "question" | "sql">): string {
  return turn.question ?? oneLine(turn.sql ?? "");
}

export function addTurn(turns: Turn[], turn: Pick<Turn, "id" | "question" | "sql">): Turn[] {
  const added: Turn = {
    ...turn,
    status: "running",
    startedAt: Date.now(),
    stream: INITIAL_STREAM_STATE,
    result: null,
    error: null
  };
  return [...turns, added].slice(-MAX_TURNS);
}

export function updateRunning(turns: Turn[], id: number, changes: Partial<Turn>): Turn[] {
  return turns.map((turn) => (turn.id === id && turn.status === "running" ? { ...turn, ...changes } : turn));
}

export function previousTurns(turns: Turn[]): Nl2SqlRequest["previous_turns"] {
  return turns
    .flatMap(({ question, sql, status, stream }) => {
      const answered = sql !== null || stream.outcome?.kind === "clarification";
      return question !== null && status === "done" && answered ? [{ question, sql }] : [];
    })
    .slice(-MAX_PREVIOUS_TURNS);
}

export function stepLabel(step: string): string {
  const [name, attempt] = step.split(" #");
  const label = STEP_LABELS[name] ?? name;
  return attempt ? `${label} again` : label;
}

export function turnSummary(turn: Turn): string {
  if (turn.status === "running") return "Running";
  if (turn.status === "stopped") return "Stopped";
  const outcome = turn.stream.outcome?.kind;
  if (outcome === "clarification") return "Needs an answer";
  if (outcome === "refusal") return "Not answered";
  if (!turn.result) return STATUS_LABELS.failed;
  if (turn.result.status !== "succeeded") return STATUS_LABELS[turn.result.status];
  return plural(turn.result.rows.length, "row");
}

function byRowCount(first: CatalogTable, second: CatalogTable): number {
  return (second.estimated_row_count ?? 0) - (first.estimated_row_count ?? 0);
}

export function pluralNoun(tableName: string): string {
  const words = tableName.toLowerCase().split(NAME_SEPARATOR).filter(Boolean);
  const last = words.pop() ?? "";
  const lastPlural = (() => {
    if (last.endsWith("s")) return last;
    if (ES_ENDING.test(last)) return `${last}es`;
    if (CONSONANT_Y_ENDING.test(last)) return `${last.slice(0, -1)}ies`;
    return `${last}s`;
  })();
  return [...words, lastPlural].join(" ");
}

function timeExample(tables: CatalogTable[]): string | null {
  const table = tables.find((candidate) => candidate.columns.some((column) => TIME_TYPE.test(column.data_type)));
  return table ? `How many ${pluralNoun(table.table_name)} were there each month?` : null;
}

function relationExample(tables: CatalogTable[]): string | null {
  const rowCounts = new Map(
    tables.map((table) => [`${table.schema_name}.${table.table_name}`, table.estimated_row_count ?? 0])
  );
  for (const child of tables)
    for (const key of child.foreign_keys) {
      const parentRows = rowCounts.get(`${key.referenced_schema}.${key.referenced_table}`);
      if (parentRows !== undefined && parentRows <= MAX_PARENT_ROWS)
        return `Which ${TOP_COUNT} ${pluralNoun(key.referenced_table)} have the most ${pluralNoun(child.table_name)}?`;
    }
  return null;
}

function generalExamples(catalog: Catalog): string[] {
  const tables = catalog.tables.toSorted(byRowCount);
  const [largest] = tables;
  return [
    largest ? `How many ${pluralNoun(largest.table_name)} are there?` : null,
    timeExample(tables),
    relationExample(tables)
  ].filter((example): example is string => example !== null);
}

export function exampleQuestions(saved: string[], catalog: Catalog | null): string[] {
  const general = catalog ? generalExamples(catalog) : [];
  return [...new Set([...saved, ...general])].slice(0, EXAMPLE_COUNT);
}
