import type { HistoryItem, QueryRun } from "./api";

export const EMPTY_VALUE = "–";
const EMPTY_CELL = "NULL";
const PERCENT = 100;
const FRACTION_DIGITS = 2;
const DATE_TIME = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });
const COMPACT = new Intl.NumberFormat("en-US", { notation: "compact" });
const WHITESPACE = /\s+/g;

export const STATUS_LABELS: Record<QueryRun["status"], string> = {
  succeeded: "Succeeded",
  failed: "Failed",
  rejected: "Rejected",
  timed_out: "Timed out"
};

export const SOURCE_LABELS: Record<HistoryItem["source"], string> = { agent: "Ask", manual: "SQL" };

export function formatCell(value: unknown, isMeasure: boolean): string {
  if (value === null || value === undefined) return EMPTY_CELL;
  if (typeof value === "object") return JSON.stringify(value);
  if (isMeasure && typeof value === "number") return formatNumber(value);
  return String(value);
}

export function formatPercent(ratio: number): string {
  return `${(ratio * PERCENT).toFixed(1)}%`;
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return EMPTY_VALUE;
  return value.toLocaleString("en-US", { maximumFractionDigits: FRACTION_DIGITS });
}

export function formatCompact(value: number): string {
  return COMPACT.format(value);
}

export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null) return EMPTY_VALUE;
  return milliseconds >= 1000 ? `${(milliseconds / 1000).toFixed(1)} s` : `${milliseconds} ms`;
}

export function plural(count: number, word: string): string {
  return `${count.toLocaleString("en-US")} ${word}${count === 1 ? "" : "s"}`;
}

export function oneLine(text: string): string {
  return text.replace(WHITESPACE, " ").trim();
}

export function formatDateTime(value: string): string {
  return DATE_TIME.format(new Date(value));
}

export function chartDataUri(format: "svg" | "png", content: string): string {
  const mediaType = format === "svg" ? "image/svg+xml" : "image/png";
  return `data:${mediaType};base64,${content}`;
}
