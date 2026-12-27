import { expect, test, type Page } from "@playwright/test";

const DEMO_VCF = "/e2e/sample/demo_grch38.vcf";

/** The big number under a label on the Summary page. */
const stat = (page: Page, label: string) =>
  page.getByRole("main").getByText(label, { exact: true }).locator("xpath=following-sibling::p[1]");

test("upload the demo VCF, follow the progress, read the results", async ({ page }) => {
  const account = { email: `e2e-${Date.now()}@example.com`, password: "correct horse battery" };
  // Through the API: account.spec.ts tests the form. The page gets the same cookie.
  expect((await page.request.post("/api/auth/register", { data: account })).status()).toBe(201);

  await test.step("upload", async () => {
    await page.goto("/analyses/new");
    await page.locator("#vcf").setInputFiles(DEMO_VCF);
    await expect(page.getByTestId("chosen-file")).toContainText("demo_grch38.vcf");
    await page.getByLabel("Analysis name").fill("E2E demo");
    await page.getByLabel(/only public or anonymised data/).check();
    await page.getByRole("button", { name: "Check genome build" }).click();
    await expect(page.getByLabel("Genome build")).toHaveValue("GRCh38");
    await page.getByRole("button", { name: "Confirm build and start" }).click();
  });

  await test.step("progress", async () => {
    await expect(page.getByRole("heading", { name: "Analysing E2E demo" })).toBeVisible();
    const done = async () =>
      Number(await page.getByRole("progressbar").getAttribute("aria-valuenow", { timeout: 1_000 }));
    const first = await done();
    await expect.poll(done).toBeGreaterThan(first); // it moves without a page reload
    await expect(page).toHaveURL(/\/jobs\/[\w-]+\/summary$/, { timeout: 45_000 });
  });

  await test.step("summary", async () => {
    await expect(stat(page, "Total variants")).toHaveText("100");
    await expect(stat(page, "Passed QC")).toHaveText("90"); // 10 demo variants are made to fail
    await expect(stat(page, "Shortlisted")).toHaveText("20");
    await expect(page.getByRole("main").getByText(/Research use only\. Not a diagnostic tool/)).toBeVisible();
  });

  await test.step("variants and drawer", async () => {
    await page.getByRole("navigation", { name: "Results" }).getByRole("link", { name: "Variants" }).click();
    const drawer = page.getByRole("complementary", { name: "Details for MSH2" });
    const row = page.getByRole("row").filter({ hasText: "MSH2" });
    await expect(row).toContainText("Pathogenic");
    await expect(drawer).toHaveCount(0); // the page opens with the top variant, PTEN
    await row.getByRole("button").click();

    // A chip's address only: this network has no internet, and the fake paper does not exist.
    const claims = drawer.getByRole("listitem");
    await expect(claims.filter({ hasText: "ClinVar lists the MSH2 variant" }).getByRole("link"))
      .toHaveAttribute("href", "https://www.ncbi.nlm.nih.gov/clinvar/variation/231037/");
    await expect(claims.filter({ hasText: "Variants in MSH2 altered protein function" }).getByRole("link"))
      .toHaveAttribute("href", /^https:\/\/pubmed\.ncbi\.nlm\.nih\.gov\/99\d{7}\/$/);
    await expect(drawer.getByText("Research use only")).toBeVisible();
  });
});
