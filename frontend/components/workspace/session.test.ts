import { describe, expect, it } from "vitest";
import { catalog, catalogColumn, catalogTable, foreignKey, queryRun } from "@/lib/test-fixtures";
import {
  addTurn,
  exampleQuestions,
  pluralNoun,
  previousTurns,
  sessionLanguage,
  stepLabel,
  turnSummary,
  turnTitle,
  updateRunning,
  type Turn
} from "./session";

function turn(id: number, changes: Partial<Turn> = {}): Turn {
  const [added] = addTurn([], { id, question: `Question ${id}`, sql: null });
  return { ...added, status: "done", sql: `SELECT ${id}`, ...changes };
}

const result = queryRun({ rows: [[42]], row_count: 1 });

describe("turns", () => {
  it("ignores an answer that comes after the turn stopped or was removed", () => {
    const stopped = [turn(1, { status: "stopped" })];
    expect(updateRunning(stopped, 1, { result })).toEqual(stopped);
    expect(updateRunning([], 1, { result })).toEqual([]);
  });

  it("updates only the running turn with the same id", () => {
    const turns = [turn(1), turn(2, { status: "running" })];
    const updated = updateRunning(turns, 2, { status: "done", result });
    expect(updated[0]).toBe(turns[0]);
    expect(updated[1]).toMatchObject({ status: "done", result });
  });

  it("keeps the last 20 turns", () => {
    const turns = Array.from({ length: 25 }, (_, index) => index).reduce<Turn[]>(
      (all, id) => addTurn(all, { id, question: null, sql: "SELECT 1" }),
      []
    );
    expect(turns.map(({ id }) => id)).toEqual(Array.from({ length: 20 }, (_, index) => index + 5));
  });
});

describe("previousTurns", () => {
  it("sends the question and SQL of the last three answers, never results", () => {
    const turns = [1, 2, 3, 4].map((id) => turn(id, { result }));
    expect(previousTurns(turns)).toEqual([
      { question: "Question 2", sql: "SELECT 2" },
      { question: "Question 3", sql: "SELECT 3" },
      { question: "Question 4", sql: "SELECT 4" }
    ]);
  });

  it("keeps a clarification without SQL", () => {
    const asked = turn(1, {
      sql: null,
      stream: { steps: [], outcome: { kind: "clarification", language: "en", question: "Which year?" } }
    });
    expect(previousTurns([asked])).toEqual([{ question: "Question 1", sql: null }]);
  });

  it("skips manual SQL, stopped, running and unanswered turns", () => {
    expect(
      previousTurns([
        turn(1, { question: null }),
        turn(2, { status: "stopped" }),
        turn(3, { status: "running" }),
        turn(4, { sql: null })
      ])
    ).toEqual([]);
  });
});

describe("labels", () => {
  it("names the steps and their retries", () => {
    expect(stepLabel("retrieve")).toBe("Finding tables");
    expect(stepLabel("generate #2")).toBe("Writing SQL again");
  });

  it("summarizes a turn", () => {
    expect(turnSummary(turn(1, { result }))).toBe("1 row");
    expect(turnSummary(turn(1, { status: "stopped" }))).toBe("Stopped");
    expect(turnSummary(turn(1))).toBe("Failed");
    const rejected = queryRun({ status: "rejected" });
    expect(turnSummary(turn(1, { result: rejected }))).toBe("Rejected");
  });
});

describe("exampleQuestions", () => {
  const table = (name: string, rows: number, types: string[] = ["integer"], references: string[] = []) =>
    catalogTable({
      schema_name: "shop",
      table_name: name,
      estimated_row_count: rows,
      columns: types.map((data_type) => catalogColumn({ data_type })),
      foreign_keys: references.map((referenced_table) => foreignKey({ referenced_schema: "shop", referenced_table }))
    });
  const shop = catalog([
    table("store", 12, ["integer"], ["city"]),
    table("city", 8),
    table("receipt", 50000, ["integer", "timestamp with time zone"], ["store"]),
    table("receipt_line", 120000, ["integer"], ["receipt", "product"]),
    table("product", 300)
  ]);

  it("builds a count, a monthly trend and a top list from the catalog", () => {
    expect(exampleQuestions([], shop)).toEqual([
      "How many receipt lines are there?",
      "How many receipts were there each month?",
      "Which 10 products have the most receipt lines?"
    ]);
  });

  it("puts the saved examples first and fills up to three", () => {
    expect(exampleQuestions(["One?", "Two?"], shop)).toEqual(["One?", "Two?", "How many receipt lines are there?"]);
    expect(exampleQuestions(["One?", "Two?", "Three?", "Four?"], shop)).toEqual(["One?", "Two?", "Three?"]);
  });

  it("leaves out the examples the catalog cannot support", () => {
    const plain = catalog([table("city", 8)]);
    expect(exampleQuestions([], plain)).toEqual(["How many cities are there?"]);
  });

  it("turns table names into plural nouns", () => {
    expect(["product", "city", "box", "branch", "orders", "payment_method", "Day"].map(pluralNoun)).toEqual([
      "products",
      "cities",
      "boxes",
      "branches",
      "orders",
      "payment methods",
      "days"
    ]);
  });

  it("has no examples before the catalog is loaded", () => {
    expect(exampleQuestions([], null)).toEqual([]);
  });
});

describe("sessionLanguage", () => {
  it("uses the last question language and English before any question", () => {
    expect(sessionLanguage({ language: "tr" })).toBe("tr");
    expect(sessionLanguage({ language: null })).toBe("en");
  });
});

describe("turnTitle", () => {
  it("shows the question, or the SQL on one line", () => {
    expect(turnTitle({ question: "Kaç mağaza var?", sql: "SELECT 1" })).toBe("Kaç mağaza var?");
    expect(turnTitle({ question: null, sql: "SELECT name\n  FROM   region\n" })).toBe("SELECT name FROM region");
  });
});
