import { expect, test, type Page } from "@playwright/test";
import { button, createRetailConnection, expectNoOverflowWhenNarrow, selectConnection } from "./helpers";

const CONNECTION = "ER retail";
const DRAG_PX = 160;
const LIGHT_CHANNEL_MIN = 200;

const tableNode = (page: Page, name: string) => page.locator(`.react-flow__node[data-id="retail.${name}"]`);
const details = (page: Page) => page.getByRole("region", { name: "Table details" });

async function darkestChannel(page: Page, selector: string): Promise<number> {
  const color = await page
    .locator(selector)
    .first()
    .evaluate((element) => getComputedStyle(element).backgroundColor);
  return Math.min(...(color.match(/\d+/g) ?? []).slice(0, 3).map(Number));
}

async function emphasis(page: Page, name: string): Promise<string> {
  const className = await tableNode(page, name).locator(":scope > div").getAttribute("class");
  return className ?? "";
}

test.beforeAll(async ({ request }) => {
  await createRetailConnection(request, CONNECTION);
});

test.beforeEach(async ({ page }) => {
  await selectConnection(page, "/er-diagram", CONNECTION);
  await expect(tableNode(page, "receipt_line")).toBeVisible();
});

test("keeps the menu order and a light canvas in a dark system theme", async ({ page }) => {
  await expect(page.getByRole("navigation").getByRole("link")).toHaveText([
    "Workspace",
    "History",
    "Data Dictionary",
    "ER Diagram",
    "Connections"
  ]);
  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator(".react-flow")).toHaveCSS("color-scheme", "light");
  for (const selector of ["[aria-label=Diagram]", ".react-flow__controls-button"])
    expect(await darkestChannel(page, selector)).toBeGreaterThan(LIGHT_CHANNEL_MIN);
});

test("finds tables by table or column name", async ({ page }) => {
  await page.getByLabel("Search tables and columns").fill("floor_area");
  await expect(page.getByText("1 of 13 tables")).toBeVisible();
  const list = page.getByRole("region", { name: "Tables" });
  await expect(list.getByRole("button")).toHaveCount(1);
  await expect(list.getByRole("button", { name: "store", exact: true })).toBeVisible();
  expect(await emphasis(page, "store")).toContain("match");
  expect(await emphasis(page, "receipt")).toContain("dimmed");
  await page.getByLabel("Search tables and columns").fill("");
  await expect(page.getByText("13 tables", { exact: true })).toBeVisible();
});

test("highlights the relations of a table and shows its columns", async ({ page }) => {
  await tableNode(page, "receipt").click();
  await expect(details(page).getByRole("heading", { level: 2 })).toHaveText("receipt");
  expect(await emphasis(page, "receipt")).toContain("selected");
  expect(await emphasis(page, "store")).toContain("related");
  expect(await emphasis(page, "region")).toContain("dimmed");
  await expect(details(page).getByRole("listitem").filter({ hasText: "issued_at" })).toContainText("timestamp");
  await expect(details(page)).toContainText("receipt.store_id → store.store_id");
  await details(page).getByRole("button", { name: "store", exact: true }).click();
  await expect(details(page).getByRole("heading", { level: 2 })).toHaveText("store");
  await page.keyboard.press("Escape");
  await expect(details(page)).toHaveCount(0);
  expect(await emphasis(page, "region")).not.toContain("dimmed");
});

test("works with the keyboard", async ({ page }) => {
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByLabel("Search tables and columns").focus();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(button(page, "campaign")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(button(page, "campaign")).toHaveAttribute("aria-pressed", "true");
  await expect(details(page).getByRole("heading", { level: 2 })).toHaveText("campaign");
});

test("moves a table by dragging", async ({ page }) => {
  const node = tableNode(page, "region");
  const before = await node.boundingBox();
  if (!before) throw new Error("region is not on the canvas");
  await page.mouse.move(before.x + 20, before.y + 10);
  await page.mouse.down();
  await page.mouse.move(before.x + 20 - DRAG_PX, before.y + 10 + DRAG_PX, { steps: 8 });
  await page.mouse.up();
  const after = await node.boundingBox();
  expect(after?.x).toBeLessThan(before.x - DRAG_PX / 2);
  expect(after?.y).toBeGreaterThan(before.y + DRAG_PX / 2);
});

test("shows a plain error when the diagram cannot load", async ({ page }) => {
  await page.route("**/api/connections/*/er", (route) =>
    route.fulfill({ status: 502, json: { detail: "psycopg.OperationalError" } })
  );
  await button(page, "Refresh").click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("The server could not finish this request.");
  await expect(page.getByText("psycopg.OperationalError")).toBeHidden();
});

test("fits a narrow screen with the details open", async ({ page }) => {
  await button(page, "receipt").click();
  await expectNoOverflowWhenNarrow(page);
  await expect(details(page).getByRole("heading", { level: 2 })).toBeVisible();
  await expect(tableNode(page, "receipt")).toBeVisible();
});
