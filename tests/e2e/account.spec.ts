import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "correct horse battery";

async function logIn(page: Page, email: string, password: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

async function expectDashboard(page: Page, email: string) {
  await expect(page.getByRole("heading", { name: "No analyses yet" })).toBeVisible();
  await expect(page.getByText("Research use only").first()).toBeVisible();
  await page.getByRole("button", { name: "Account menu" }).click();
  await expect(page.getByRole("menu")).toContainText(email);
}

test("register, log out, wrong password, log in again", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.com`; // new, so the test can run again on one stack

  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  const create = page.getByRole("button", { name: "Create account" });
  await expect(create).toBeDisabled(); // until the user agrees to upload no patient data
  await page.getByRole("checkbox").check();
  await create.click();
  await expectDashboard(page, email);

  await page.getByRole("menuitem", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/"); // the session is really gone, not only the page
  await expect(page).toHaveURL(/\/login/);

  await logIn(page, email, "not the password");
  await expect(page.getByText("Email or password is wrong.")).toBeVisible();
  await expect(page).toHaveURL(/\/login/);

  await logIn(page, email, PASSWORD);
  await expectDashboard(page, email);
});
