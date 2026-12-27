import { expect, type Page } from "@playwright/test";

const DEMO_VCF = "/e2e/sample/demo_grch38.vcf";

/** A new user, logged in. Through the API: account.spec.ts tests the form. The page gets the cookie. */
export async function newUser(page: Page) {
  const data = { email: `e2e-${Date.now()}@example.com`, password: "correct horse battery" };
  expect((await page.request.post("/api/auth/register", { data })).status()).toBe(201);
}

/** Upload the demo VCF through the upload page. Ends on the progress page of the running job. */
export async function uploadDemo(page: Page, name: string) {
  await page.goto("/analyses/new");
  await page.locator("#vcf").setInputFiles(DEMO_VCF);
  await expect(page.getByTestId("chosen-file")).toContainText("demo_grch38.vcf");
  await page.getByLabel("Analysis name").fill(name);
  await page.getByLabel(/only public or anonymised data/).check();
  await page.getByRole("button", { name: "Check genome build" }).click();
  await expect(page.getByLabel("Genome build")).toHaveValue("GRCh38");
  await page.getByRole("button", { name: "Confirm build and start" }).click();
  await expect(page.getByRole("heading", { name: `Analysing ${name}` })).toBeVisible();
}

/** The badge at the top of the page (X-09). First make sure the right screen is open. */
export async function expectResearchOnly(page: Page) {
  await page.evaluate(() => scrollTo(0, 0)); // an earlier click may have scrolled down
  await expect(page.getByRole("banner").getByText("Research use only", { exact: true })).toBeInViewport();
}

/** The progress bar's value, 0 to 100. */
export async function percentDone(page: Page) {
  return Number(await page.getByRole("progressbar").getAttribute("aria-valuenow", { timeout: 1_000 }));
}
