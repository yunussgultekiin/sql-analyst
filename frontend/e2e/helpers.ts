import { expect, type APIRequestContext, type Page } from "@playwright/test";

const NARROW_VIEWPORT = { width: 390, height: 844 };
const SEMANTIC_REQUEST = "**/api/connections/*/semantic";

export const RETAIL = { host: "retail-db", port: 5432, database: "retail", user: "analyst", password: "e2e-analyst" };

type SensitiveColumn = { schema_name: string; table_name: string; column_name: string };
type Overview = { sensitive_columns?: SensitiveColumn[]; example_questions?: string[] };

export const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });

export const openPage = (page: Page, name: string) => page.getByRole("navigation").getByRole("link", { name }).click();

export async function createRetailConnection(request: APIRequestContext, name: string): Promise<number> {
  const response = await request.post("/api/connections", {
    data: {
      name,
      database_type: "postgresql",
      host: RETAIL.host,
      port: RETAIL.port,
      database_name: RETAIL.database,
      username: RETAIL.user,
      password: RETAIL.password
    }
  });
  return (await response.json()).connection_id;
}

export async function mockSemantic(page: Page, overview: Overview) {
  const json = { sensitive_columns: [], example_questions: [], ...overview };
  await page.route(SEMANTIC_REQUEST, (route) => route.fulfill({ json }));
}

export async function selectConnection(page: Page, path: string, name: string) {
  await page.goto(path);
  await page.getByLabel("Connection", { exact: true }).selectOption(name);
}

export async function expectNoOverflowWhenNarrow(page: Page) {
  await page.setViewportSize(NARROW_VIEWPORT);
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth))
    .toBe(0);
}
