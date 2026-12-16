import { expect, test, type Page, type Request } from "@playwright/test";
import {
  button,
  createRetailConnection,
  expectNoOverflowWhenNarrow,
  mockSemantic,
  openPage,
  selectConnection
} from "./helpers";

const SLOW_ANSWER_MS = 6000;
const COUNT_QUESTION = "How many stores are there?";
const TYPE_QUESTION = "Show them by type";
const TURKISH_TYPE_QUESTION = "Mağazaları tipe göre göster by type";

const turn = (page: Page, title: string) => page.getByRole("article").filter({ hasText: title });
const cell = (page: Page, name: string) => page.getByRole("cell", { name, exact: true });
const composer = (page: Page) => page.getByRole("tabpanel");
const OFFLINE_TEXT = "The model is offline. You can still use the SQL tab.";

async function ask(page: Page, question: string): Promise<Request> {
  const sent = page.waitForRequest("**/api/nl2sql");
  await page.getByLabel("Question", { exact: true }).fill(question);
  await page.keyboard.press("Enter");
  return sent;
}

async function askAndWait(page: Page, question: string, summary: string) {
  const request = await ask(page, question);
  await expect(turn(page, question).getByRole("heading")).toContainText(summary, { timeout: 30_000 });
  return request.postDataJSON().previous_turns;
}

async function writeSql(page: Page, sql: string) {
  await page.getByRole("tab", { name: "SQL" }).click();
  await page.locator(".monaco-editor .view-lines").click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.insertText(sql);
}

async function runSql(page: Page, sql: string) {
  await writeSql(page, sql);
  await page.keyboard.press("ControlOrMeta+Enter");
}

test.beforeAll(async ({ request }) => {
  for (const name of ["Workspace A", "Workspace B"]) await createRetailConnection(request, name);
});

test.beforeEach(async ({ page }) => {
  await selectConnection(page, "/workspace", "Workspace A");
  await expect(button(page, "receipt_line")).toBeVisible();
});

const kpi = (page: Page, label: string) =>
  page.locator("dl > div").filter({ has: page.getByText(label, { exact: true }) });

test("answers a question with a KPI card, table, SQL and details", async ({ page }) => {
  expect(await askAndWait(page, COUNT_QUESTION, "1 row")).toEqual([]);
  await expect(turn(page, COUNT_QUESTION).getByRole("heading")).toContainText("Ask");
  await expect(kpi(page, "Store count")).toContainText("12");
  await expect(cell(page, "12")).toBeVisible();
  await expect(page.getByText("Assumptions")).toHaveCount(0);
  await page.getByText("Details", { exact: true }).click();
  await expect(page.locator("pre", { hasText: /Aggregate .*cost=/ })).toBeVisible();
  await expect(page.getByText(/Writing SQL: /)).toBeVisible();
  await page.locator("summary", { hasText: "SQL" }).click();
  await button(page, "Edit in SQL").click();
  await expect(page.locator(".monaco-editor .view-lines")).toContainText("count(*)");
});

test("writes the analysis in the language of the question", async ({ page }) => {
  await askAndWait(page, TURKISH_TYPE_QUESTION, "2 rows");
  await expect(kpi(page, "Satır")).toContainText("2");
  await expect(page.getByRole("figure").locator("figcaption")).toContainText("Store type bazında store count");
  await page.getByText("Details", { exact: true }).click();
  await expect(cell(page, "Measure")).toBeVisible();
  const run = page.waitForRequest("**/api/queries/run");
  await runSql(page, "SELECT store_type, count(*) AS store_count FROM retail.store GROUP BY store_type");
  expect((await run).postDataJSON().language).toBe("tr");
  await expect(page.getByRole("article").last().locator("dl")).toContainText("Satır");
});

test("asks before the AI status is known", async ({ page }) => {
  await page.route("**/api/agent/status", () => undefined);
  await page.reload();
  await expect(button(page, "receipt_line")).toBeVisible();
  expect(await askAndWait(page, COUNT_QUESTION, "1 row")).toEqual([]);
});

test("sends earlier questions and SQL with a follow-up, never results", async ({ page }) => {
  await askAndWait(page, COUNT_QUESTION, "1 row");
  await runSql(page, "SELECT name FROM retail.region");
  await expect(cell(page, "Marmara")).toBeVisible();
  await page.getByRole("tab", { name: "Ask" }).click();
  expect(await askAndWait(page, TYPE_QUESTION, "2 rows")).toEqual([
    { question: COUNT_QUESTION, sql: "SELECT count(*) AS store_count FROM retail.store" }
  ]);
  await expect(cell(page, "online")).toBeVisible();
  await expect(cell(page, "12")).toBeHidden();
  await turn(page, COUNT_QUESTION).getByRole("button", { expanded: false }).click();
  await expect(cell(page, "12")).toBeVisible();
});

test("continues after a clarification", async ({ page }) => {
  await askAndWait(page, "Explain sales", "Needs an answer");
  await expect(page.getByText("Which year?")).toBeVisible();
  expect(await askAndWait(page, "2025", "Needs an answer")).toEqual([{ question: "Explain sales", sql: null }]);
});

test("shows a refusal and an AI error", async ({ page }) => {
  await askAndWait(page, "Delete all stores", "Not answered");
  await expect(page.getByText("I can only read data.")).toBeVisible();
  await askAndWait(page, "Give me a broken answer", "Failed");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("The AI could not answer this question.");
  expect(await askAndWait(page, COUNT_QUESTION, "1 row")).toEqual([]);
});

test("ignores the answer that comes after cancel", async ({ page }) => {
  await ask(page, "Count stores slowly");
  await expect(page.getByRole("status").getByText("Writing SQL")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("timer")).toHaveText(/0:0[1-9]/);
  await expect(page.getByRole("list", { name: "Steps" }).getByRole("listitem")).toHaveText([/^✓Finding tables\d/, "Writing SQL"]);
  await button(page, "Cancel").click();
  await expect(turn(page, "slowly")).toContainText("Stopped");
  await page.waitForTimeout(SLOW_ANSWER_MS);
  await expect(turn(page, "slowly")).toContainText("Stopped");
  await expect(page.getByRole("table")).toHaveCount(0);
  expect(await askAndWait(page, COUNT_QUESTION, "1 row")).toEqual([]);
});

test("ignores a query result that comes after cancel", async ({ page }) => {
  await page.route("**/api/queries/run", async (route) => {
    const response = await route.fetch();
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.fulfill({ response }).catch(() => undefined);
  });
  await runSql(page, "SELECT name FROM retail.region");
  await button(page, "Cancel").click();
  await page.waitForTimeout(2500);
  await expect(page.getByRole("article")).toContainText("Stopped");
  await expect(page.getByRole("table")).toHaveCount(0);
});

test("new chat forgets the questions, also the running one", async ({ page }) => {
  await askAndWait(page, COUNT_QUESTION, "1 row");
  await ask(page, "Count stores slowly");
  await button(page, "New chat").click();
  await expect(page.getByRole("article")).toHaveCount(0);
  await page.waitForTimeout(SLOW_ANSWER_MS);
  await expect(page.getByRole("article")).toHaveCount(0);
  expect(await askAndWait(page, TYPE_QUESTION, "2 rows")).toEqual([]);
});

test("keeps the work when the page changes", async ({ page }) => {
  await askAndWait(page, COUNT_QUESTION, "1 row");
  await ask(page, "Count stores slowly");
  await openPage(page, "History");
  await expect(page.getByRole("heading", { name: "History" })).toBeVisible();
  await openPage(page, "Workspace");
  await expect(turn(page, "slowly").getByRole("heading")).toContainText("1 row", { timeout: 30_000 });
  await expect(turn(page, COUNT_QUESTION)).toBeVisible();
});

test("clears the work when the connection changes", async ({ page }) => {
  await askAndWait(page, COUNT_QUESTION, "1 row");
  await ask(page, "Count stores slowly");
  const picker = page.getByLabel("Connection", { exact: true });
  await picker.selectOption("Workspace B");
  await expect(page.getByRole("article")).toHaveCount(0);
  await page.waitForTimeout(SLOW_ANSWER_MS);
  await expect(page.getByRole("article")).toHaveCount(0);
  expect(await askAndWait(page, COUNT_QUESTION, "1 row")).toEqual([]);
});

test("explains a SQL error", async ({ page }) => {
  await runSql(page, "DELETE FROM retail.region");
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "Only SELECT queries can run here. Nothing was changed."
  );
  await expect(page.getByRole("article").getByRole("heading")).toContainText("Rejected");
});

test("adds names from the data panel", async ({ page }) => {
  await page.getByLabel("Search tables and columns").fill("floor_area");
  await expect(button(page, "receipt_line")).toHaveCount(0);
  await page.getByLabel("Columns of store").click();
  await expect(page.getByRole("listitem").filter({ hasText: "floor_area_m2" }).last()).toContainText("integer");
  await button(page, "store").click();
  await button(page, "floor_area_m2").click();
  await expect(page.getByLabel("Question", { exact: true })).toHaveValue("store floor_area_m2 ");
  await writeSql(page, "SELECT name FROM ");
  await button(page, "store").click();
  await page.keyboard.press("ControlOrMeta+Enter");
  await expect(page.getByRole("article")).toContainText("12 rows");
});

test("follows the AI status and works without other servers", async ({ page }) => {
  const outside: string[] = [];
  page.on("request", (request) => {
    if (/^https?:/.test(request.url()) && !request.url().includes("127.0.0.1")) outside.push(request.url());
  });
  let available = false;
  await page.route("**/api/agent/status", (route) => route.fulfill({ json: { available, model: "fake-model" } }));
  await page.clock.install();
  await page.reload();
  const model = page.getByRole("status", { name: "Language model" });
  await expect(model).toContainText("fake-model");
  await expect(model).toContainText("Offline");
  await expect(page.getByText(OFFLINE_TEXT)).toBeVisible();
  await expect(button(page, "Ask")).toBeDisabled();
  await runSql(page, "SELECT name FROM retail.region");
  await expect(cell(page, "Marmara")).toBeVisible();
  await page.getByRole("tab", { name: "Ask" }).click();
  available = true;
  await page.clock.fastForward(31_000);
  await expect(model).toContainText("Online");
  await expect(page.getByText(OFFLINE_TEXT)).toBeHidden();
  expect(outside).toEqual([]);
});

test("starts with example questions about the connection", async ({ page }) => {
  await expect(page.getByRole("heading", { name: "Ask about Workspace A" })).toBeVisible();
  const examples = page.getByRole("list", { name: "Example questions" }).getByRole("button");
  await expect(examples).toHaveCount(3);
  const first = await examples.first().innerText();
  await examples.first().click();
  const question = page.getByLabel("Question", { exact: true });
  await expect(question).toHaveValue(first);
  await expect(question).toBeFocused();
});

test("shows the saved example questions first", async ({ page }) => {
  const saved = ["Which region sells most?", "Top 5 products", "Sales by month"];
  await mockSemantic(page, { example_questions: saved });
  await page.reload();
  const examples = page.getByRole("list", { name: "Example questions" });
  for (const question of saved) await expect(examples.getByRole("button", { name: question })).toBeVisible();
});

test("keeps the input in place, with the newest turn at the bottom", async ({ page }) => {
  const before = await composer(page).boundingBox();
  await askAndWait(page, COUNT_QUESTION, "1 row");
  await askAndWait(page, TYPE_QUESTION, "2 rows");
  await expect(page.getByRole("article").first()).toContainText(COUNT_QUESTION);
  await expect(page.getByRole("article").last()).toContainText(TYPE_QUESTION);
  expect(await composer(page).boundingBox()).toEqual(before);
  await page.getByRole("tab", { name: "SQL" }).click();
  await expect(page.locator(".monaco-editor")).toBeVisible();
  expect(await composer(page).boundingBox()).toEqual(before);
  await expect(page.getByRole("article").last()).toBeInViewport();
  await expect(page.getByRole("tab", { name: "SQL" })).toBeInViewport();
});

test("fits a narrow screen", async ({ page }) => {
  await askAndWait(page, COUNT_QUESTION, "1 row");
  await expectNoOverflowWhenNarrow(page);
  await page.getByRole("tab", { name: "SQL" }).click();
  await expectNoOverflowWhenNarrow(page);
});
