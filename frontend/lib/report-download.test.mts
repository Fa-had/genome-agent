import assert from "node:assert/strict";
import { test } from "node:test";

import { fetchReportPdf } from "./report-download.ts";

const answer = (status: number, message = "") => async () =>
  Response.json({ error: { code: "ANY", message } }, { status });

test("the PDF is requested from the report URL with the login cookie", async () => {
  const calls: unknown[][] = [];
  const { blob, filename } = await fetchReportPdf("job-1", async (...args) => {
    calls.push(args);
    return new Response("%PDF-", {
      headers: { "Content-Disposition": 'attachment; filename="demo-report.pdf"' },
    });
  });
  assert.deepEqual(calls, [["/api/jobs/job-1/report?format=pdf", { credentials: "include" }]]);
  assert.equal(await blob.text(), "%PDF-");
  assert.equal(filename, "demo-report.pdf");
});

test("a missing file name falls back to a default", async () => {
  assert.equal((await fetchReportPdf("job-1", answer(200))).filename, "job-report.pdf");
});

test("each failure gives a clear message", async () => {
  await assert.rejects(fetchReportPdf("job-1", answer(404, "The report is not ready yet")), /not ready yet/);
  await assert.rejects(fetchReportPdf("job-1", answer(404, "Job not found")), /This job no longer exists/);
  await assert.rejects(fetchReportPdf("job-1", answer(403)), /do not have access/);
  await assert.rejects(fetchReportPdf("job-1", answer(401)), /Log in again/);
  await assert.rejects(fetchReportPdf("job-1", answer(500)), /could not be created/);
  const offline = async () => {
    throw new TypeError("Failed to fetch");
  };
  await assert.rejects(fetchReportPdf("job-1", offline), /Could not reach the server/);
});
