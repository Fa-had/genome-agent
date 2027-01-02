import { readFile } from "node:fs/promises";

import { expect, test, type Locator, type Page } from "@playwright/test";

import { expectResearchOnly, newUser, percentDone, uploadDemo } from "./helpers";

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

/** Is the variant's mark drawn? IGV paints on canvases, so look for the mark's colour. */
const markDrawn = (view: Locator) =>
  view.locator("canvas").evaluateAll((canvases) => (canvases as HTMLCanvasElement[]).some((canvas) => {
    if (!canvas.width || !canvas.height) return false;
    const { data } = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height);
    for (let i = 0; i < data.length; i += 4) {
      if (data[i] === 126 && data[i + 1] === 34 && data[i + 2] === 206 && data[i + 3] === 255) return true;
    }
    return false;
  }));

test("upload the demo VCF, read the results, chat, download the report", async ({ page, baseURL }) => {
  const outside: string[] = []; // everything the browser asks another server for
  page.on("request", (r) => {
    if (/^(http|ws)/.test(r.url()) && !r.url().startsWith(baseURL!)) outside.push(r.url());
  });
  await newUser(page);

  await test.step("dashboard and upload page", async () => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "No analyses yet" })).toBeVisible();
    await expectResearchOnly(page);
    await page.goto("/analyses/new");
    await expect(page.getByRole("button", { name: "Check genome build" })).toBeVisible();
    await expectResearchOnly(page);
  });

  await uploadDemo(page, "E2E demo");

  await test.step("progress", async () => {
    const first = await percentDone(page);
    // It moves without a page reload, and within 4 seconds (FR-09). A step takes about 1 s here.
    await expect.poll(() => percentDone(page), { timeout: 4_000, intervals: [100] }).toBeGreaterThan(first);
    await expectResearchOnly(page);

    // A refresh keeps every line of the history.
    const log = page.getByRole("region", { name: "Live log" }).getByRole("log");
    const before = await log.innerText();
    expect(before).toContain("read_vcf");
    await page.reload();
    await expect.poll(() => log.innerText()).toContain(before);
    await expect(page).toHaveURL(/\/jobs\/[\w-]+\/summary$/, { timeout: 45_000 });
  });

  await test.step("summary", async () => {
    await expect(stat(page, "Total variants")).toHaveText("100");
    await expect(stat(page, "Passed QC")).toHaveText("90"); // 10 demo variants are made to fail
    await expect(stat(page, "Shortlisted")).toHaveText("20");
    await expect(page.getByRole("main").getByText(/Research use only\. Not a diagnostic tool/)).toBeVisible();
    await expectResearchOnly(page);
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
    await expectResearchOnly(page);
  });

  await test.step("genome view, without internet", async () => {
    for (const gene of ["PTEN", "MSH2"]) {
      const row = page.getByRole("row").filter({ hasText: gene }).first();
      const [, chrom, pos] = (await row.getByRole("button").innerText()).match(/^(chr\w+):(\d+) /)!;
      await row.getByRole("button").click();
      const view = page.getByRole("region", { name: "Genome view" });
      await expect(view.getByText(`${chrom}:${+pos - 50}-${+pos + 50}`)).toBeVisible();
      await expect.poll(() => markDrawn(view)).toBe(true);
      await view.getByRole("button", { name: "Zoom in to the letters" }).click();
      await view.getByRole("button", { name: "Show ±50 bp" }).click();
    }
    expect(outside).toEqual([]);
  });

  await test.step("chat", async () => {
    await openTab(page, "Chat");
    const chat = page.getByRole("log", { name: "Conversation" });
    await expect(page.getByLabel("Ask about this job's data")).toBeVisible();
    await expectResearchOnly(page);
    const stream = await ask(page, "What do the papers say about the function of MSH2 in cells?");
    expect(stream).toContain('"status":"writing"'); // the AI wrote it; some questions need no AI
    const answer = chat.getByRole("paragraph").filter({ hasText: "Variants in MSH2 altered protein function" });
    await expect(answer.getByRole("link")).toHaveAttribute("href", /^https:\/\/pubmed\.ncbi\.nlm\.nih\.gov\/99\d{7}\/$/);

    // A suggestion is sent as it is: the half-typed question and the keyboard focus stay.
    const box = page.getByLabel("Ask about this job's data");
    await box.fill("My half-typed question");
    const suggested = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/chat"));
    await page.getByRole("button", { name: /\?$/ }).first().click();
    await (await suggested).finished();
    await expect(box).toHaveValue("My half-typed question");
    await expect(box).toBeFocused();
    await expect(page.getByRole("button", { name: "Send" })).toBeEnabled();

    const sources = await chat.getByRole("link").count();
    const declined = await ask(page, "Should I stop taking aspirin?");
    expect(declined).not.toContain('"status":"writing"'); // never sent to the AI
    await expect(chat.getByText("I cannot help with diagnosis, health risk or treatment.")).toBeVisible();
    await expect(chat.getByRole("link")).toHaveCount(sources); // and nothing is cited for it
  });

  await test.step("report and downloads", async () => {
    await openTab(page, "Report");
    await expect(page.getByRole("main").getByText("ClinVar lists the MSH2 variant").first()).toBeVisible();
    await expectResearchOnly(page);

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
