import { describe, expect, it } from "vitest";
import { INITIAL_STREAM_STATE, parseSseBuffer, reduceStreamEvent, type StreamEvent } from "./nl2sql-stream";

function run(events: StreamEvent[]) {
  return events.reduce(reduceStreamEvent, INITIAL_STREAM_STATE);
}

describe("parseSseBuffer", () => {
  it("parses complete events and keeps the partial rest", () => {
    const buffer = 'event: step_started\ndata: {"step":"retrieve"}\n\nevent: step_fin';
    const { events, rest } = parseSseBuffer(buffer);
    expect(events).toEqual([{ name: "step_started", data: { step: "retrieve" } }]);
    expect(rest).toBe("event: step_fin");
  });

  it("skips events with invalid JSON", () => {
    expect(parseSseBuffer("event: error\ndata: not json\n\n").events).toEqual([]);
  });
});

describe("reduceStreamEvent", () => {
  it("tracks steps and finishes them with their duration", () => {
    const state = run([
      { name: "step_started", data: { step: "retrieve" } },
      { name: "step_finished", data: { step: "retrieve", duration: 400 } },
      { name: "step_started", data: { step: "generate" } }
    ]);
    expect(state.steps).toEqual([
      { step: "retrieve", durationMs: 400, running: false },
      { step: "generate", durationMs: null, running: true }
    ]);
    expect(state.outcome).toBeNull();
  });

  it("turns sql_ready into a sql outcome and stops running steps", () => {
    const state = run([
      { name: "step_started", data: { step: "validate" } },
      { name: "sql_ready", data: { sql: "SELECT 1", language: "tr", agent_run_id: 7 } }
    ]);
    expect(state.steps[0].running).toBe(false);
    expect(state.outcome).toEqual({ kind: "sql", language: "tr", sql: "SELECT 1", usage: null, agentRunId: 7 });
  });

  it("maps clarification, refusal and error with their language", () => {
    expect(run([{ name: "clarification", data: { question: "Which year?", language: "en" } }]).outcome).toEqual({
      kind: "clarification",
      language: "en",
      question: "Which year?"
    });
    expect(run([{ name: "refusal", data: { message: "Sadece okuma", language: "tr" } }]).outcome).toEqual({
      kind: "refusal",
      language: "tr",
      message: "Sadece okuma"
    });
    expect(run([{ name: "error", data: { message: "Agent is down" } }]).outcome).toEqual({
      kind: "error",
      language: null,
      message: "Agent is down"
    });
  });

  it("ignores unknown languages", () => {
    expect(run([{ name: "refusal", data: { message: "No", language: "de" } }]).outcome?.language).toBeNull();
  });
});
