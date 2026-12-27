import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

const DEMO_VCF = "/e2e/sample/demo_grch38.vcf";

/** The big number under a label on the Summary page. */
const stat = (page: Page, label: string) =>
  page.getByRole("main").getByText(label, { exact: true }).locator("xpath=following-sibling::p[1]");

const openTab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Results" }).getByRole("link", { name }).click();

/** Ask in the Chat tab. Returns the raw reply stream once it is complete. */
async function ask(page: Page, question: string) {
  const reply = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/chat"));
  await page.getByLabel("Ask about this job's data").fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  return (await reply).text();
}

/** Click a button on the Report tab and return the file the browser saved. */
async function download(page: Page, button: string) {
  const saved = page.waitForEvent("download");
  await page.getByRole("button", { name: button }).click();
  const file = await saved;
  return { name: file.suggestedFilename(), bytes: await readFile(await file.path()) };
}

test("upload the demo VCF, read the results, chat, download the report", async ({ page }) => {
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
    await openTab(page, "Variants");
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

  await test.step("chat", async () => {
    await openTab(page, "Chat");
    const chat = page.getByRole("log", { name: "Conversation" });
    const stream = await ask(page, "What do the papers say about the function of MSH2 in cells?");
    expect(stream).toContain('"status":"writing"'); // the AI wrote it; some questions need no AI
    const answer = chat.getByRole("paragraph").filter({ hasText: "Variants in MSH2 altered protein function" });
    await expect(answer.getByRole("link")).toHaveAttribute("href", /^https:\/\/pubmed\.ncbi\.nlm\.nih\.gov\/99\d{7}\/$/);

    const sources = await chat.getByRole("link").count();
    const declined = await ask(page, "Should I stop taking aspirin?");
    expect(declined).not.toContain('"status":"writing"'); // never sent to the AI
    await expect(chat.getByText("I cannot help with diagnosis, health risk or treatment.")).toBeVisible();
    await expect(chat.getByRole("link")).toHaveCount(sources); // and nothing is cited for it
  });

  await test.step("report and downloads", async () => {
    await openTab(page, "Report");
    await expect(page.getByRole("main").getByText("ClinVar lists the MSH2 variant").first()).toBeVisible();

    const pdf = await download(page, "PDF report");
    expect(pdf.name).toBe("E2E_demo-report.pdf");
    expect(pdf.bytes.subarray(0, 5).toString()).toBe("%PDF-");
    expect(pdf.bytes.toString("latin1").trimEnd().endsWith("%%EOF")).toBe(true); // not cut off

    const csv = await download(page, "Variant table (CSV)");
    expect(csv.name).toBe("E2E_demo-variants.csv");
    const [disclaimer, header, ...rows] = csv.bytes.toString("utf8").trimEnd().split("\r\n");
    expect(disclaimer).toBe("Research use only. Not a diagnostic tool.");
    expect(header).toMatch(/^rank,research_priority_score,gene,/);
    expect(rows).toHaveLength(90); // the same number as "Passed QC" on the Summary
  });
});
