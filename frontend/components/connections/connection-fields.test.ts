import { describe, expect, it } from "vitest";
import { findErrors, initialFields, shownPort, toSettings } from "./connection-fields";

const TYPES = [
  { code: "postgresql", display_name: "PostgreSQL", default_port: 5432 },
  { code: "sqlite", display_name: "SQLite", default_port: null }
];
const EMPTY = initialFields(null);

describe("connection form", () => {
  it("fills the default port until another one is written", () => {
    expect(shownPort(EMPTY, TYPES)).toBe("5432");
    expect(shownPort({ ...EMPTY, port: "" }, TYPES)).toBe("");
    expect(shownPort({ ...EMPTY, port: "5433" }, TYPES)).toBe("5433");
  });

  it("sends only the file path for SQLite", () => {
    const fields = {
      ...EMPTY,
      database_type: "sqlite",
      host: "db",
      username: "analyst",
      password: "secret",
      database_name: " /data/shop.db "
    };
    expect(toSettings(fields, "")).toEqual({
      database_type: "sqlite",
      host: null,
      port: null,
      database_name: "/data/shop.db",
      username: null,
      password: null
    });
  });

  it("lists the missing fields in form order", () => {
    expect(Object.keys(findErrors(EMPTY, "5432"))).toEqual(["host", "database_name"]);
    expect(Object.keys(findErrors({ ...EMPTY, database_type: "sqlite" }, ""))).toEqual(["database_name"]);
  });

  it.each(["", "0", "65536", "54a"])("rejects the port %j", (port) => {
    expect(findErrors(EMPTY, port).port).toBeDefined();
  });
});
