import { describe, expect, it } from "vitest";
import { connection } from "@/lib/test-fixtures";
import { schemaStatus, tableCountText } from "./connection-provider";

const EARLIER = "2026-01-01T12:00:00Z";
const EDITED = "2026-01-02T10:00:00Z";
const LATER = "2026-01-03T10:00:00Z";

describe("schemaStatus", () => {
  it("tells a never prepared connection from an outdated and a ready one", () => {
    expect(schemaStatus(connection(), {})).toBe("notPrepared");
    expect(schemaStatus(connection({ ai_prepared_at: EARLIER, updated_at: EDITED }), {})).toBe("outdated");
    expect(schemaStatus(connection({ ai_prepared_at: LATER, updated_at: EDITED }), {})).toBe("ready");
  });

  it("prefers the state of a preparation in this session", () => {
    const failed = { 1: { status: "failed" as const, error: { title: "The agent is offline." } } };
    expect(schemaStatus(connection({ ai_prepared_at: LATER }), failed)).toBe("failed");
    expect(schemaStatus(connection(), { 1: { status: "preparing" } })).toBe("preparing");
  });
});

describe("tableCountText", () => {
  it("shows no count before preparation and counts tables after it", () => {
    expect(tableCountText(connection(), "notPrepared")).toBeNull();
    expect(tableCountText(connection(), "preparing")).toBe("Counting tables…");
    expect(tableCountText(connection({ table_count: 1 }), "ready")).toBe("1 table");
    expect(tableCountText(connection({ table_count: 13 }), "ready")).toBe("13 tables");
  });
});
