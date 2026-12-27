import { expect, test } from "@playwright/test";

import { newUser, percentDone, uploadDemo } from "./helpers";

const NAME = "E2E cancel";

test("cancel a running job, retry it, delete it", async ({ page }) => {
  await newUser(page);
  await uploadDemo(page, NAME);
  const link = page.url();
  const cancelled = page.getByRole("heading", { name: /^You cancelled the job at step \d/ });

  await test.step("cancel, and it stays cancelled", async () => {
    await expect.poll(() => percentDone(page)).toBeGreaterThan(0); // a saved step, to resume from
    await page.getByRole("button", { name: "Cancel analysis" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Cancel analysis" }).click();
    await expect(cancelled).toBeVisible();
    const stoppedAt = await cancelled.textContent();

    // Longer than the rest of the job takes (1 s per step), so a worker that went on would be done.
    await page.waitForTimeout(10_000);
    await page.reload();
    await expect(cancelled).toHaveText(stoppedAt!);
    await expect(page).toHaveURL(link);
  });

  await test.step("retry until done", async () => {
    await page.getByRole("button", { name: /^Retry from / }).click();
    await expect(page).toHaveURL(`${link}/summary`, { timeout: 30_000 });
    const messages = async () => {
      const { events } = await (await page.request.get(`${link.replace("/jobs/", "/api/jobs/")}/events`)).json();
      return events.map((e: { message: string }) => e.message);
    };
    // Polled: the worker writes this event just after the job's state is done.
    await expect.poll(async () => (await messages()).at(-1)).toBe("job done");
    expect(await messages()).toContainEqual(expect.stringMatching(/^resuming after step /)); // not from the start
  });

  await test.step("delete", async () => {
    await page.goto("/");
    await expect(page.getByRole("row").filter({ hasText: NAME })).toContainText("Done");
    await page.getByRole("button", { name: `Delete ${NAME}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete job" }).click();
    await expect(page.getByText(NAME)).toHaveCount(0);
    await page.reload(); // gone on the server too, not only on this page
    await expect(page.getByRole("heading", { name: "No analyses yet" })).toBeVisible();

    await page.goto(link);
    await expect(page.getByRole("heading", { name: "We could not find that page" })).toBeVisible();
  });
});
