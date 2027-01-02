import { expect, test, type Page } from "@playwright/test";

import { newUser } from "./helpers";

const VCF = "/e2e/sample/demo_grch38.vcf";
const HEAD = "##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n";

const pageWidth = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth);

test("Dashboard, Variants and Report fit a phone, and a tap shows the details", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await newUser(page);
  const { id } = await (await page.request.post("/api/jobs/demo")).json();
  await expect
    .poll(async () => (await (await page.request.get(`/api/jobs/${id}`)).json()).state, { timeout: 50_000 })
    .toBe("done");

  await page.goto("/");
  await expect(page.getByRole("link", { name: "Open results" })).toBeAttached();
  expect(await pageWidth(page)).toBe(375);

  await page.goto(`/jobs/${id}/report`);
  await expect(page.getByRole("heading", { name: "Variant research report" })).toBeVisible();
  expect(await pageWidth(page)).toBe(375);

  await page.goto(`/jobs/${id}/variants`);
  await expect(page.locator("tbody tr").nth(2)).toBeVisible();
  expect(await pageWidth(page)).toBe(375);
  await page.locator("tbody tr").nth(2).click();
  await expect(page.getByRole("complementary").getByRole("heading").first()).toBeInViewport({ ratio: 1 });
});

test("the name follows a new file, and a hidden wrong setting is explained", async ({ page }) => {
  await newUser(page);
  await page.goto("/analyses/new");
  await page.locator("#vcf").setInputFiles({ name: "first.vcf", mimeType: "text/plain", buffer: Buffer.from(HEAD) });
  await expect(page.getByLabel("Analysis name")).toHaveValue("first");
  await page.locator("#vcf").setInputFiles(VCF);
  await expect(page.getByLabel("Analysis name")).toHaveValue("demo_grch38");

  const section = page.getByRole("button", { name: "Advanced QC settings" });
  await section.click();
  await page.getByLabel("Shortlist size").fill("500");
  await section.click();
  await page.getByLabel(/only public or anonymised data/).check();
  await page.getByRole("button", { name: "Check genome build" }).click();
  await expect(page.getByText("Shortlist size must be a whole number from 1 to 100.")).toBeVisible();
  await expect(page.getByLabel("Shortlist size")).toBeVisible();
});
