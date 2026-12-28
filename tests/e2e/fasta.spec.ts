import { expect, test, type Page } from "@playwright/test";

import { expectResearchOnly, newUser } from "./helpers";

// T-33 (FR-14): the real comparison on the server, through the page.
const A = "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTACAAAATGTCATTAATGCT";
const B = A.slice(0, 26) + "G" + A.slice(27, 44) + A.slice(47); // 27 A>G, 45-47 missing

async function choose(page: Page, which: "A (reference)" | "B (query)", name: string, text: string) {
  const file = { name, mimeType: "text/plain", buffer: Buffer.from(text) };
  await page.getByLabel(`Choose Sequence ${which}`).setInputFiles(file);
}

test("compare two FASTA files, then a bad file and files over the limit", async ({ page }) => {
  await newUser(page);
  await page.goto("/fasta");
  await expectResearchOnly(page);
  const compare = page.getByRole("button", { name: "Compare sequences" });
  await expect(compare).toBeDisabled();

  await choose(page, "A (reference)", "a.fa", `>a\n${A}\n`);
  await choose(page, "B (query)", "b.fa", `>b\n${B}\n>second\nACGT\n`);
  await compare.click();
  await expect(page.getByTestId("stat-identity")).toHaveText("92.2%"); // 47 of 51 columns
  await expect(page.getByText("Sequence B: the file has 2 records.")).toBeVisible();
  const rows = page.getByRole("table").locator("tbody tr");
  await expect(rows).toHaveText([/27\s*substitution\s*A\s*G/i, /45–47\s*deletion\s*TAA\s*—/i]);
  await page.screenshot({ path: test.info().outputPath("1-result.png"), fullPage: true });

  await choose(page, "B (query)", "bad.fa", ">b\nACGT\nHELLO\n");
  await expect(rows).toHaveCount(0); // the old result is gone
  await compare.click();
  await expect(page.getByText("Sequence B: 'E' is not a DNA letter (line 3 of the file).")).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("2-bad-file.png") });

  await choose(page, "B (query)", "long.fa", `>b\n${"ACGT".repeat(2501)}\n`);
  await compare.click();
  await expect(page.getByText("Sequence B: The sequence has 10,004 bp. The limit is 10,000 bp.")).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("3-too-long.png") });

  await choose(page, "B (query)", "huge.fa", `>b\n${"A".repeat(2 * 1024 * 1024)}\n`);
  await compare.click();
  await expect(page.getByText(/^huge\.fa is .+ The limit is 1 MB per file/)).toBeVisible();
});
