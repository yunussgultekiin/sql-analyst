import { expect, test, type Page } from "@playwright/test";
import { button, createRetailConnection, expectNoOverflowWhenNarrow, mockSemantic, selectConnection } from "./helpers";

const CONNECTION = "Dictionary retail";
const PROTECTED = { sensitive_columns: [{ schema_name: "retail", table_name: "customer", column_name: "email" }] };

const tables = (page: Page) => page.getByRole("region", { name: "Tables" });
const details = (page: Page, table: string) => page.getByRole("region", { name: `retail.${table}` });
const columnRow = (page: Page, column: string) => page.getByRole("row").filter({ hasText: column });

test.beforeAll(async ({ request }) => {
  await createRetailConnection(request, CONNECTION);
});

test.beforeEach(async ({ page }) => {
  await mockSemantic(page, PROTECTED);
  await selectConnection(page, "/data-dictionary", CONNECTION);
  await expect(tables(page).getByRole("button").first()).toBeVisible();
});

test("lists the tables with row counts and shows the columns", async ({ page }) => {
  await expect(page.getByRole("heading", { name: `Data Dictionary · ${CONNECTION}` })).toBeVisible();
  const store = tables(page).getByRole("button", { name: /^store\b/ });
  await expect(store).toContainText(/\d/);
  await store.click();
  await expect(store).toHaveAttribute("aria-current", "true");
  const panel = details(page, "store");
  await expect(panel.getByRole("columnheader")).toHaveText(["Column", "Type", "Nullable", "Key"]);
  await expect(columnRow(page, "store_id")).toContainText("PK");
  await expect(columnRow(page, "city_id")).toContainText("FK → retail.city");
  await expect(columnRow(page, "floor_area_m2")).toContainText("integerYes");
  await expect(columnRow(page, "store_type")).toContainText("textNo");
});

test("marks protected columns", async ({ page }) => {
  await tables(page)
    .getByRole("button", { name: /^customer\b/ })
    .click();
  await expect(columnRow(page, "email")).toContainText("Protected");
  await expect(columnRow(page, "phone")).not.toContainText("Protected");
});

test("searches tables and columns", async ({ page }) => {
  const search = page.getByLabel("Search tables and columns");
  await search.fill("floor_area");
  await expect(tables(page).getByRole("button")).toHaveCount(1);
  await expect(details(page, "store")).toBeVisible();
  await search.fill("no such name");
  await expect(page.getByText("No tables or columns match")).toBeVisible();
});

test("opens the table in the ER diagram", async ({ page }) => {
  await tables(page)
    .getByRole("button", { name: /^store\b/ })
    .click();
  await page.getByRole("link", { name: "Open in ER Diagram" }).click();
  await expect(page).toHaveURL(/\/er-diagram\?table=retail\.store$/);
  await expect(page.getByRole("region", { name: "Table details" })).toContainText("store");
  await expect(button(page, "store")).toHaveAttribute("aria-pressed", "true");
});

test("works with the keyboard and fits a narrow screen", async ({ page }) => {
  await page.getByLabel("Search tables and columns").focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(tables(page).getByRole("button").nth(1)).toHaveAttribute("aria-current", "true");
  await expectNoOverflowWhenNarrow(page);
});
