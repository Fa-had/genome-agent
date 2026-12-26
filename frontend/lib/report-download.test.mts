import assert from "node:assert/strict";
import { test } from "node:test";

import { fetchDownload } from "./report-download.ts";

const answer = (status: number, message = "") => async () =>
  Response.json({ error: { code: "ANY", message } }, { status });

test("the PDF is requested from the report URL with the login cookie", async () => {
  const calls: unknown[][] = [];
  const { blob, filename } = await fetchDownload("job-1", "pdf", async (...args) => {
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
  assert.equal((await fetchDownload("job-1", "pdf", answer(200))).filename, "job-report.pdf");
});

test("the Markdown report uses the same request and messages", async () => {
  const { blob, filename } = await fetchDownload("job-1", "md", async () => new Response("# R"));
  assert.deepEqual([await blob.text(), filename], ["# R", "job-report.md"]);
  await assert.rejects(fetchDownload("job-1", "md", answer(500)), /Markdown file could not be created/);
});

test("each PDF failure gives a clear message", async () => {
  await assert.rejects(fetchDownload("job-1", "pdf", answer(404, "The report is not ready yet")), /not ready yet/);
  await assert.rejects(fetchDownload("job-1", "pdf", answer(404, "Job not found")), /This job no longer exists/);
  await assert.rejects(fetchDownload("job-1", "pdf", answer(403)), /do not have access/);
  await assert.rejects(fetchDownload("job-1", "pdf", answer(401)), /Log in again/);
  await assert.rejects(fetchDownload("job-1", "pdf", answer(401)), { status: 401 }); // the page then opens the login page
  await assert.rejects(fetchDownload("job-1", "pdf", answer(500)), /could not be created/);
  const offline = async () => {
    throw new TypeError("Failed to fetch");
  };
  await assert.rejects(fetchDownload("job-1", "pdf", offline), /Could not reach the server/);
});

test("the CSV is requested from the variants URL with the login cookie", async () => {
  const calls: unknown[][] = [];
  const { blob, filename } = await fetchDownload("job-1", "csv", async (...args) => {
    calls.push(args);
    return new Response("rank\r\n", {
      headers: { "Content-Disposition": 'attachment; filename="demo-variants.csv"' },
    });
  });
  assert.deepEqual(calls, [["/api/jobs/job-1/variants.csv", { credentials: "include" }]]);
  assert.equal(await blob.text(), "rank\r\n");
  assert.equal(filename, "demo-variants.csv");
  assert.equal((await fetchDownload("job-1", "csv", answer(200))).filename, "job-variants.csv");
});

test("each CSV failure gives a clear message", async () => {
  const unfinished = answer(404, "The analysis of this job is not finished yet");
  await assert.rejects(fetchDownload("job-1", "csv", unfinished), /variant table is not ready yet/);
  await assert.rejects(fetchDownload("job-1", "csv", answer(404, "Job not found")), /This job no longer exists/);
  await assert.rejects(fetchDownload("job-1", "csv", answer(403)), /do not have access to this variant table/);
  await assert.rejects(fetchDownload("job-1", "csv", answer(401)), /Log in again/);
  await assert.rejects(fetchDownload("job-1", "csv", answer(500)), /CSV could not be created/);
  const offline = async () => {
    throw new TypeError("Failed to fetch");
  };
  await assert.rejects(fetchDownload("job-1", "csv", offline), /Could not reach the server/);
});
