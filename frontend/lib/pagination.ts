export const PAGE_SIZE = 20;
export const FIRST_PAGE = 1;

type PageWindow = { page: number; pageCount: number; start: number; end: number };

export function pageCount(totalItems: number, pageSize = PAGE_SIZE): number {
  return Math.max(FIRST_PAGE, Math.ceil(totalItems / pageSize));
}

export function pageOffset(page: number, pageSize = PAGE_SIZE): number {
  return (page - FIRST_PAGE) * pageSize;
}

export function pageWindow(totalItems: number, requestedPage: number, pageSize = PAGE_SIZE): PageWindow {
  const count = pageCount(totalItems, pageSize);
  const page = Math.min(Math.max(requestedPage, FIRST_PAGE), count);
  const start = pageOffset(page, pageSize);
  return { page, pageCount: count, start, end: Math.min(start + pageSize, totalItems) };
}

const NEIGHBOR_PAGES = 1;
export const ELLIPSIS = "…";

export function visiblePages(page: number, count: number): (number | typeof ELLIPSIS)[] {
  const wanted = new Set([FIRST_PAGE, count]);
  for (let offset = -NEIGHBOR_PAGES; offset <= NEIGHBOR_PAGES; offset++) wanted.add(page + offset);
  const pages = [...wanted].filter((value) => value >= FIRST_PAGE && value <= count).sort((a, b) => a - b);
  const result: (number | typeof ELLIPSIS)[] = [];
  pages.forEach((value, index) => {
    if (index > 0 && value - pages[index - 1] > 1) result.push(ELLIPSIS);
    result.push(value);
  });
  return result;
}
