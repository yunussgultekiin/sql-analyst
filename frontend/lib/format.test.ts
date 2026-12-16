import { describe, expect, it } from "vitest";
import { formatCell, oneLine } from "./format";

describe("formatCell", () => {
  it("groups the digits of measures", () => {
    expect(formatCell(28565609.25, true)).toBe("28,565,609.25");
    expect(formatCell(1234.5678, true)).toBe("1,234.57");
  });

  it("keeps years, ids and codes as they are", () => {
    expect(formatCell(2025, false)).toBe("2025");
    expect(formatCell(123456, false)).toBe("123456");
  });

  it("shows empty cells and text the same way for every column", () => {
    expect(formatCell(null, true)).toBe("NULL");
    expect(formatCell("2025-01-01", true)).toBe("2025-01-01");
  });
});

describe("oneLine", () => {
  it("collapses line breaks and repeated spaces", () => {
    expect(oneLine("  SELECT name\n\tFROM   region\n")).toBe("SELECT name FROM region");
  });
});
