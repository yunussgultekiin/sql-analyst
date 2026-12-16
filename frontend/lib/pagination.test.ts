import { describe, expect, it } from "vitest";
import { ELLIPSIS, pageCount, pageWindow, visiblePages } from "./pagination";

describe("pagination", () => {
  it("counts pages and keeps one page for empty results", () => {
    expect(pageCount(500)).toBe(25);
    expect(pageCount(21)).toBe(2);
    expect(pageCount(0)).toBe(1);
  });

  it("returns the first and last page windows", () => {
    expect(pageWindow(45, 1)).toEqual({ page: 1, pageCount: 3, start: 0, end: 20 });
    expect(pageWindow(45, 3)).toEqual({ page: 3, pageCount: 3, start: 40, end: 45 });
  });

  it("clamps out of range pages and handles empty results", () => {
    expect(pageWindow(45, 99).page).toBe(3);
    expect(pageWindow(45, 0).page).toBe(1);
    expect(pageWindow(0, 1)).toEqual({ page: 1, pageCount: 1, start: 0, end: 0 });
  });

  it("collapses distant pages into ellipses", () => {
    expect(visiblePages(1, 3)).toEqual([1, 2, 3]);
    expect(visiblePages(12, 25)).toEqual([1, ELLIPSIS, 11, 12, 13, ELLIPSIS, 25]);
  });
});
