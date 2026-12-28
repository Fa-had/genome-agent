import { expect, test, type Page } from "@playwright/test";

import { expectResearchOnly } from "./helpers";

// T-38, O-01: the job from `make seed`. run.sh seeds it; this network has no internet.
const JOB = "/jobs/de300000-0000-4000-8000-000000000038";
const EMAIL = "demo@example.com";
const PASSWORD = "offline-demo-e2e";

const openTab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Results" }).getByRole("link", { name }).click();

test("the seeded demo job works without internet", async ({ page, baseURL }) => {
  const outside: string[] = [];
  page.on("request", (r) => {
    if (/^https?:/.test(r.url()) && !r.url().startsWith(baseURL!)) outside.push(r.url());
  });

  await test.step("log in and find the job", async () => {
    await page.goto("/login");
    await page.getByLabel("Email").fill(EMAIL);
    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByText("Demo analysis (pre-computed)").first()).toBeVisible();
    await expectResearchOnly(page);
  });

  await test.step("summary and variants", async () => {
    await page.goto(`${JOB}/summary`);
    await expect(page.getByRole("main").getByText("ABCA4", { exact: true }).first()).toBeVisible();
    await openTab(page, "Variants");
    const drawer = page.getByRole("complementary", { name: "Details for MYBPC3" });
    await page.getByRole("row").filter({ hasText: "MYBPC3" }).getByRole("button").click();
    await expect(drawer.getByRole("link", { name: /25335496/ }).first()).toBeVisible();
    await expectResearchOnly(page);
  });

  await test.step("chat: saved answers, and an AI question asked again", async () => {
    await openTab(page, "Chat");
    const chat = page.getByRole("log", { name: "Conversation" });
    const answer = chat.getByText(/CRB2 variants cause a syndrome characterized by/);
    await expect(answer).toHaveCount(1); // from the history

    const reply = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/chat"));
    await page.getByLabel("Ask about this job's data").fill("What syndrome do CRB2 variants cause?");
    await page.getByRole("button", { name: "Send" }).click();
    expect(await (await reply).text()).toContain('"ai_requests":0');
    await expect(answer).toHaveCount(2); // the same words, not those of the fake AI
    await expectResearchOnly(page);
  });

  await test.step("report", async () => {
    await openTab(page, "Report");
    await expect(page.getByRole("main").getByText(/ABCA4 c\.454C>T variant/).first()).toBeVisible();
    const saved = page.waitForEvent("download");
    await page.getByRole("button", { name: "PDF report" }).click();
    expect((await saved).suggestedFilename()).toBe("Demo_analysis_pre-computed-report.pdf");
    await expectResearchOnly(page);
  });

  expect(outside).toEqual([]);
});
