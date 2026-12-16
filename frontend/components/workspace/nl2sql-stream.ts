import { api, type AgentUsage, type Language, type Nl2SqlRequest } from "@/lib/api";

export type StreamEvent = { name: string; data: unknown };

const EVENT_SEPARATOR = "\n\n";
const EVENT_PREFIX = "event:";
const DATA_PREFIX = "data:";
const DEFAULT_EVENT = "message";

export function parseSseBuffer(buffer: string): { events: StreamEvent[]; rest: string } {
  const blocks = buffer.replace(/\r\n/g, "\n").split(EVENT_SEPARATOR);
  const rest = blocks.pop() ?? "";
  const events = blocks.flatMap((block) => {
    const lines = block.split("\n");
    const nameLine = lines.find((line) => line.startsWith(EVENT_PREFIX));
    const name = nameLine?.slice(EVENT_PREFIX.length).trim() ?? DEFAULT_EVENT;
    const dataText = lines
      .filter((line) => line.startsWith(DATA_PREFIX))
      .map((line) => line.slice(DATA_PREFIX.length).trimStart())
      .join("\n");
    if (!dataText) return [];
    try {
      return [{ name, data: JSON.parse(dataText) as unknown }];
    } catch {
      return [];
    }
  });
  return { events, rest };
}

type Step = { step: string; durationMs: number | null; running: boolean };

type FinalOutcome = { language: Language | null } & (
  | { kind: "sql"; sql: string; usage: AgentUsage | null; agentRunId: number | null }
  | { kind: "clarification"; question: string }
  | { kind: "refusal"; message: string }
  | { kind: "error"; message: string }
);

const LANGUAGES: readonly Language[] = ["en", "tr"];

export type StreamState = { steps: Step[]; outcome: FinalOutcome | null };

export const INITIAL_STREAM_STATE: StreamState = { steps: [], outcome: null };

type Fields = Record<string, unknown>;

function fields(data: unknown): Fields {
  return typeof data === "object" && data !== null ? (data as Fields) : {};
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function numberOrNull(value: unknown): number | null {
  return typeof value === "number" ? value : null;
}

function languageOrNull(value: unknown): Language | null {
  return LANGUAGES.find((language) => language === value) ?? null;
}

export function reduceStreamEvent(state: StreamState, event: StreamEvent): StreamState {
  const data = fields(event.data);
  const language = languageOrNull(data.language);
  switch (event.name) {
    case "step_started":
      return { ...state, steps: [...state.steps, { step: text(data.step), durationMs: null, running: true }] };
    case "step_finished":
      return {
        ...state,
        steps: state.steps.map((item) =>
          item.step === text(data.step) && item.running
            ? { ...item, running: false, durationMs: numberOrNull(data.duration) }
            : item
        )
      };
    case "sql_ready":
      return {
        steps: state.steps.map((item) => ({ ...item, running: false })),
        outcome: {
          kind: "sql",
          language,
          sql: text(data.sql),
          usage: (data.usage as AgentUsage | undefined) ?? null,
          agentRunId: numberOrNull(data.agent_run_id)
        }
      };
    case "clarification":
      return { ...state, outcome: { kind: "clarification", language, question: text(data.question) } };
    case "refusal":
      return { ...state, outcome: { kind: "refusal", language, message: text(data.message) } };
    case "error":
      return { ...state, outcome: { kind: "error", language, message: text(data.message) } };
    default:
      return state;
  }
}

const TERMINAL_EVENTS = ["sql_ready", "clarification", "refusal", "error"];
const STREAM_INTERRUPTED = "The connection to the server was interrupted.";

type EventHandler = (event: StreamEvent) => void;

export async function streamNl2Sql(request: Nl2SqlRequest, onEvent: EventHandler, signal: AbortSignal): Promise<void> {
  const reader = (await api.nl2sql(request, signal)).getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let isFinished = false;
  while (!isFinished) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parsed = parseSseBuffer(buffer);
    buffer = parsed.rest;
    for (const event of parsed.events) {
      onEvent(event);
      isFinished = isFinished || TERMINAL_EVENTS.includes(event.name);
    }
  }
  if (!isFinished) onEvent({ name: "error", data: { message: STREAM_INTERRUPTED } });
}
