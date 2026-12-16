import { expect, test, type Page } from "@playwright/test";
import { button, createRetailConnection, expectNoOverflowWhenNarrow, selectConnection } from "./helpers";

const CONNECTION = "History retail";
const REGIONS_SQL = "SELECT name FROM retail.region ORDER BY name";
const REJECTED_SQL = "DELETE FROM retail.region";
const FAILED_SQL = "SELECT 1 / (count(*) - count(*)) FROM retail.region";
const EXAMPLE_QUESTION = "Which regions are there?";

const row = (page: Page, text: string) => page.getByRole("row").filter({ hasText: text }).first();
const alert = (page: Page) => page.getByRole("main").getByRole("alert");

test.beforeAll(async ({ request }) => {
  const connectionId = await createRetailConnection(request, CONNECTION);
  for (const sql of [REGIONS_SQL, REJECTED_SQL, FAILED_SQL])
    await request.post("/api/queries/run", { data: { connection_id: connectionId, sql, source: "manual" } });
});

test.beforeEach(async ({ page }) => {
  await selectConnection(page, "/history", CONNECTION);
  await expect(row(page, REGIONS_SQL)).toBeVisible();
});

test("lists the SQL with its source, status and duration", async ({ page }) => {
  await expect(row(page, REGIONS_SQL).getByText("SQL", { exact: true })).toBeVisible();
  await expect(row(page, REGIONS_SQL)).toContainText("Succeeded");
  await expect(row(page, REGIONS_SQL)).toContainText(/\d+ ms/);
  await expect(row(page, REJECTED_SQL)).toContainText("Rejected");
  await expect(row(page, FAILED_SQL)).toContainText("Failed");
  await expect(row(page, REJECTED_SQL).getByText("Save as example")).toHaveCount(0);
});

test("explains failures in plain words", async ({ page }) => {
  await row(page, REJECTED_SQL).getByRole("button", { expanded: false }).click();
  await expect(alert(page)).toContainText("Only SELECT queries can run here. Nothing was changed.");
  await expect(alert(page)).not.toContainText("Rewrite it as a SELECT.");
  await expect(page.getByRole("list", { name: "Checks" })).toContainText("✗");
  await row(page, REJECTED_SQL).getByRole("button", { expanded: true }).click();
  await row(page, FAILED_SQL).getByRole("button", { expanded: false }).click();
  await expect(alert(page)).toContainText("The database returned an error.");
  await expect(page.getByText(/division by zero/)).toBeHidden();
  await alert(page).getByText("Technical details", { exact: true }).click();
  await expect(page.getByText(/division by zero/)).toBeVisible();
});

test("opens a query in the workspace", async ({ page }) => {
  await row(page, REGIONS_SQL).getByRole("link", { name: "Open" }).click();
  await expect(page).toHaveURL(/\/workspace$/);
  await expect(page.locator(".monaco-editor .view-lines")).toContainText("retail.region");
  await button(page, "Run").click();
  await expect(page.getByRole("cell", { name: "Marmara" })).toBeVisible();
});

test("saves a query as an example once", async ({ page }) => {
  for (const expected of ["saved", "duplicate"]) {
    await row(page, REGIONS_SQL).getByText("Save as example").click();
    await page.getByLabel("Example question").fill(EXAMPLE_QUESTION);
    await button(page, "Save").click();
    if (expected === "saved") await expect(page.getByText("Saved as an example.")).toBeVisible();
  }
  await expect(alert(page)).toContainText("An example with this question already exists");
});

test("shows a plain error when history cannot load", async ({ page }) => {
  await page.route("**/api/history?*", (route) =>
    route.fulfill({ status: 500, json: { detail: "psycopg.errors.UndefinedTable: query_history" } })
  );
  await page.reload();
  await expect(alert(page)).toContainText("The server could not finish this request.");
  await expect(page.getByText(/UndefinedTable/)).toBeHidden();
});

test("fits a narrow screen with a row open", async ({ page }) => {
  await row(page, FAILED_SQL).getByRole("button", { expanded: false }).click();
  await expectNoOverflowWhenNarrow(page);
  await expect(alert(page)).toBeVisible();
  const hiddenWidth = await page
    .locator("main table")
    .evaluate((table) => table.scrollWidth - table.parentElement!.clientWidth);
  expect(hiddenWidth).toBeLessThanOrEqual(0);
  await expect(row(page, FAILED_SQL).getByRole("link", { name: "Open" })).toBeInViewport();
});
