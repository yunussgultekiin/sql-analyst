import { expect, test, type Page } from "@playwright/test";
import { RETAIL, button, expectNoOverflowWhenNarrow } from "./helpers";

const INDEX_REQUEST = "**/api/connections/*/index";

const form = (page: Page) => page.locator("form");
const summary = (page: Page, name: string) => page.getByRole("region", { name, exact: true });
const item = (page: Page, name: string) =>
  page.getByRole("list", { name: "Saved connections" }).getByRole("listitem").filter({ hasText: name });

async function openNewForm(page: Page) {
  const list = page.getByRole("list", { name: "Saved connections" });
  await expect(page.getByText("Add a database to start.").or(list)).toBeVisible();
  const newConnection = button(page, "New connection");
  if (await newConnection.isVisible()) await newConnection.click();
  await expect(page.getByRole("heading", { name: "New connection" })).toBeVisible();
}

async function fillRetail(page: Page, name: string) {
  await openNewForm(page);
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Server").fill(RETAIL.host);
  await page.getByLabel("Database", { exact: true }).fill(RETAIL.database);
  await page.getByLabel("User", { exact: true }).fill(RETAIL.user);
  await page.getByLabel("Password").fill(RETAIL.password);
}

async function saveRetail(page: Page, name: string) {
  await fillRetail(page, name);
  await button(page, "Save").click();
  await expect(page.getByText("Connection saved")).toBeVisible();
}

test("starts with no connection and an open form", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/connections$/);
  await expect(page.getByText("Add a database to start.")).toBeVisible();
  await expect(page.getByRole("list", { name: "Saved connections" })).toHaveCount(0);
  await expect(button(page, "New connection")).toHaveCount(0);
  await expect(button(page, "Cancel")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "New connection" })).toBeVisible();
  for (const label of ["Name", "Server", "Database", "User"])
    await expect(page.getByLabel(label, { exact: true })).toHaveValue("");
});

test.beforeEach(async ({ page }) => {
  await page.goto("/connections");
  await expect(page.getByRole("heading", { name: "Connections" })).toBeVisible();
});

test("tests a connection before saving it", async ({ page }) => {
  await fillRetail(page, "Not saved");
  await expect(page.getByLabel("Port")).toHaveValue("5432");
  await button(page, "Test connection").click();
  await expect(form(page).getByText("✓ Connected in")).toBeVisible();
  await page.getByLabel("User", { exact: true }).fill("someone");
  await expect(form(page).getByText("✓ Connected in")).toBeHidden();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Connections" })).toBeVisible();
  await expect(item(page, "Not saved")).toHaveCount(0);
});

for (const [label, value, title] of [
  ["Password", "", "This database needs a password."],
  ["Password", "wrong", "The user name or password is incorrect."],
  ["Server", "no-such-host", "The server address could not be found."],
  ["Port", "5999", "The server did not accept the connection."],
  ["Database", "missing", "This database could not be found."]
])
  test(`explains the error for ${label} "${value}"`, async ({ page }) => {
    await fillRetail(page, "Broken");
    await page.getByLabel(label, { exact: true }).fill(value);
    await button(page, "Test connection").click();
    const error = form(page).getByRole("alert");
    await expect(error).toContainText(title);
    await expect(error.locator("pre")).toBeHidden();
    await error.getByText("Technical details").click();
    await expect(error.locator("pre")).not.toBeEmpty();
    await expect(error).not.toContainText(RETAIL.password);
  });

test("marks the missing fields", async ({ page }) => {
  await openNewForm(page);
  await button(page, "Save").click();
  await expect(page.getByText("Enter a name.")).toBeVisible();
  await expect(page.getByText("Enter the server address.")).toBeVisible();
  await expect(page.getByText("Enter the database name.")).toBeVisible();
  await expect(page.getByLabel("Name", { exact: true })).toBeFocused();
});

test("keeps a used name error at the name field", async ({ page }) => {
  await saveRetail(page, "Retail used");
  await fillRetail(page, "Retail used");
  await button(page, "Save").click();
  await expect(page.getByLabel("Name", { exact: true })).toHaveAccessibleDescription(
    "A connection with this name already exists"
  );
});

test("saves without waiting for AI", async ({ page }) => {
  let finishIndexing = () => {};
  const held = new Promise<void>((resolve) => (finishIndexing = resolve));
  await page.route(INDEX_REQUEST, async (route) => {
    await held;
    await route.continue();
  });
  await saveRetail(page, "Retail copy");
  await expect(item(page, "Retail copy")).toContainText("Preparing schema…");
  await expect(page.getByLabel("Connection", { exact: true })).toContainText("Retail copy");
  await page.getByRole("link", { name: "History" }).click();
  const sidebar = page.getByRole("complementary");
  await expect(sidebar).toContainText("PostgreSQL · Preparing schema…");
  finishIndexing();
  await expect(sidebar).toContainText("PostgreSQL · Schema prepared", { timeout: 60_000 });
  await page.reload();
  await expect(sidebar).toContainText("PostgreSQL · Schema prepared");
});

test("offers to prepare AI again after a failure", async ({ page }) => {
  await page.route(INDEX_REQUEST, (route) => route.fulfill({ status: 503, json: { detail: "agent is off" } }), {
    times: 1
  });
  await saveRetail(page, "Retail retry");
  const panel = summary(page, "Retail retry");
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel).toContainText("Preparation failed");
  await expect(page.getByText("Connection saved")).toBeHidden();
  await page.reload();
  await item(page, "Retail retry").getByRole("button").click();
  await expect(panel).toContainText("Not prepared yet");
  await expect(panel).toContainText("AI preparedNot yet");
  await expect(panel).toContainText("TablesNot prepared yet");
  await panel.getByRole("button", { name: "Prepare AI again" }).click();
  await expect(panel).toContainText("Schema prepared", { timeout: 60_000 });
  await expect(item(page, "Retail retry")).toContainText("Schema prepared");
  await expect(panel.getByRole("alert")).toHaveCount(0);
});

test("needs only a name and a file path for SQLite", async ({ page }) => {
  await openNewForm(page);
  await page.getByLabel("Database type").selectOption("SQLite");
  for (const label of ["Server", "Port", "User", "Password"])
    await expect(page.getByLabel(label, { exact: true })).toHaveCount(0);
  await page.getByLabel("Name", { exact: true }).fill("Shop file");
  await page.getByLabel("File path").fill("/tmp/missing.db");
  await button(page, "Test connection").click();
  await expect(form(page).getByRole("alert")).toContainText("This database could not be found.");
  await page.getByLabel("File path").fill("/tmp/shop.db");
  await button(page, "Test connection").click();
  await expect(form(page).getByText("✓ Connected in")).toBeVisible();
  await button(page, "Save").click();
  await expect(summary(page, "Shop file")).toContainText("File/tmp/shop.db");
  await expect(summary(page, "Shop file")).not.toContainText("Server");
});

test("asks for the password again when the server changes", async ({ page }) => {
  await saveRetail(page, "Retail moved");
  await button(page, "Edit").click();
  await expect(page.getByRole("heading", { name: "Edit Retail moved" })).toBeFocused();
  await expect(page.getByLabel("Password")).toHaveValue("");
  await button(page, "Test connection").click();
  await expect(form(page).getByText("✓ Connected in")).toBeVisible();
  await page.getByLabel("Server").fill("sql-analyst-e2e-retail-db-1");
  await button(page, "Test connection").click();
  await expect(form(page).getByRole("alert")).toContainText("This database needs a password.");
  await button(page, "Save").click();
  await expect(form(page).getByRole("alert")).toContainText("Enter the password again");
  await page.getByLabel("Password").fill(RETAIL.password);
  await button(page, "Save").click();
  await expect(summary(page, "Retail moved")).toContainText("Serversql-analyst-e2e-retail-db-1:5432");
});

test("deletes only after confirmation", async ({ page }) => {
  await saveRetail(page, "Retail old");
  await button(page, "Delete").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Delete “Retail old”?");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  await expect(button(page, "Delete")).toBeFocused();
  await button(page, "Delete").click();
  await dialog.getByRole("button", { name: "Delete connection" }).click();
  await expect(page.getByText("Connection deleted")).toBeVisible();
  await expect(item(page, "Retail old")).toHaveCount(0);
});

test("shows a summary of the chosen connection", async ({ page }) => {
  await saveRetail(page, "Retail summary");
  await expect(form(page)).toHaveCount(0);
  const panel = summary(page, "Retail summary");
  await expect(panel.getByRole("heading")).toBeFocused();
  for (const text of ["EnginePostgreSQL", "Serverretail-db:5432", "Databaseretail", "Useranalyst", "Tables"])
    await expect(panel).toContainText(text);
  await expect(panel).not.toContainText(RETAIL.password);
  const card = item(page, "Retail summary");
  await expect(card).toContainText("PostgreSQL");
  await expect(card).toContainText("Database: retail");
  await expect(card).toContainText("User: analyst");
  await expect(card).toContainText(/\d+ tables/, { timeout: 60_000 });
  await expect(card.getByRole("button")).toHaveAttribute("aria-current", "true");
  await button(page, "Test connection").click();
  await expect(panel.getByText("Connected in")).toBeVisible();
});

test("opens the form in the panel and goes back on cancel", async ({ page }) => {
  await saveRetail(page, "Retail form");
  await button(page, "Edit").click();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Retail form");
  await button(page, "Cancel").click();
  await expect(summary(page, "Retail form").getByRole("heading")).toBeFocused();
  await button(page, "New connection").click();
  await expect(page.getByRole("heading", { name: "New connection" })).toBeFocused();
  await button(page, "Cancel").click();
  await expect(form(page)).toHaveCount(0);
});

test("fits a narrow screen", async ({ page }) => {
  await saveRetail(page, "Retail narrow");
  await expectNoOverflowWhenNarrow(page);
  await button(page, "Edit").click();
  await expectNoOverflowWhenNarrow(page);
});
