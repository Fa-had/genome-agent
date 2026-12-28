import { expect, test, type Page } from "@playwright/test";

import { newUser, uploadDemo } from "./helpers";

const GENE = "PTEN"; // the top variant of the demo job
const NAME = "E2E private";

test("a wrong address shows the 404 page", async ({ page }) => {
  const response = await page.goto("/no-such-page");
  expect(response!.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "We could not find that page" })).toBeVisible();
});

test("only the owner can open a job", async ({ page: owner, browser }) => {
  await newUser(owner);
  await uploadDemo(owner, NAME);
  const link = owner.url();
  await expect(owner).toHaveURL(`${link}/summary`, { timeout: 45_000 });
  await expect(owner.getByRole("main").getByText(GENE, { exact: true })).toBeVisible(); // there is data to hide

  /** Nothing of the job on the page. */
  const expectNoData = async (page: Page) => {
    await expect(page.locator("body")).not.toContainText(GENE);
    await expect(page.locator("body")).not.toContainText(NAME);
  };

  await test.step("another user", async () => {
    const other = await (await browser.newContext()).newPage();
    await newUser(other);
    const statuses: number[] = [];
    other.on("response", (r) => {
      if (r.url().includes("/api/jobs/")) statuses.push(r.status());
    });
    for (const address of [link, `${link}/summary`, `${link}/variants`, `${link}/chat`, `${link}/report`]) {
      await other.goto(address);
      await expect(other.getByRole("heading", { name: "This analysis belongs to another account" })).toBeVisible();
      await expectNoData(other);
    }
    // The server refuses too; a page that only hides the data would get a 200.
    expect(new Set(statuses)).toEqual(new Set([403]));

    await other.goto(`${link}/chat`);
    await expect(other.getByRole("heading", { name: "This analysis belongs to another account" })).toBeVisible();
    await expect(other.getByLabel("Ask about this job's data")).toHaveCount(0); // no box to type in
    const chat = `${link.replace("/jobs/", "/api/jobs/")}/chat`;
    const question = { question: `What is known about ${GENE}?` };
    const refused = await other.request.post(chat, { data: question });
    expect(refused.status()).toBe(403);
    expect((await refused.json()).error.code).toBe("NOT_OWNER");
    // The same request works for the owner, so it is refused because of the user.
    expect((await owner.request.post(chat, { data: question })).status()).toBe(200);
  });

  await test.step("a logged-out visitor", async () => {
    const visitor = await (await browser.newContext()).newPage();
    await visitor.goto(`${link}/variants`);
    await expect(visitor).toHaveURL(/\/login\?next=/);
    await expect(visitor.getByRole("heading", { name: "Log in" })).toBeVisible();
    await expectNoData(visitor);
    expect(new URL(visitor.url()).searchParams.get("next")).toBe(new URL(`${link}/variants`).pathname);
  });
});
