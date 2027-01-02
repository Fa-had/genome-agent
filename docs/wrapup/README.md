# Final demo · 19 January 2027

Research use only

Open [the presentation](final.pptx) in slideshow mode. Keep [Genome-demo.mp4](Genome-demo.mp4) in the same folder so the button on slide 3 works. If the slide viewer blocks local links, open the MP4 directly. The three-minute recording uses captions and has no audio. The deck includes speaker notes.

The [final report](Final-report.pdf) and its [editable source](Final-report.md) use the [recorded evaluation](../../evaluation/final_results.md). The requirement checklist is on pages 4–5. The [project guide](../../PROJECT_DOCUMENTATION.md) defines the release checks in section 14.

## Rehearsal route

| Presenter | Slides | What to show |
| --- | --- | --- |
| Fahad | 1 | Start the timer. Ask how a reader could check a statement in a long report. |
| Arif and Rimon | 2 | Explain filtering, the research priority score, evidence retrieval and verification. |
| Mehedi | 3 | Use the saved job or the linked recording. Follow the steps below. |
| Arif | 4 | Compare hidden labels with CADD. Explain why visible labels inflate recall. |
| Rimon | 5–6 | Compare first answers with the verifier off and on. Separate valid citations from factual support. |
| Fahad and Arif | 7–8 | Explain annotation time, replay conditions and study limits. |
| Everyone | 9 | Stop the timer and practise the three answers. Record any follow-up questions. |

1. Open **Demo analysis (pre-computed)**. Point out the 100 input variants, 90 passing quality control and 10 shortlisted. Use the saved job even if the dashboard also lists recent online runs.
2. Select **Variants**, then **MYBPC3**. Show the score breakdown and PMID 25335496. External links need internet access.
3. In **Chat**, enter this exact saved question, including punctuation. “What syndrome do CRB2 variants cause?”
4. Open **Report**. Locate the ABCA4 statement and download **PDF report**. Point out the source and footer.

### Timed team rehearsals

| Run | Scenario | Date and speakers | Elapsed (mm:ss) | Issue and owner |
| --- | --- | --- | --- | --- |
| 1 | Full talk and saved job | Pending | — | — |
| 2 | Wi-Fi off, including chat and PDF | Pending | — | — |
| 3 | Switch to video, then take questions | Pending | — | — |

Time the actual presenters. A recorded walkthrough or automated browser test does not count as a team rehearsal.

## Dry run on 1 January 2027

- [x] Built a separate Compose project on the development laptop with fresh volumes and local-only ports. Ran `make up`, waited for four healthy services, then ran `make seed`. The seed loaded 100 variants and 14 chat messages.
- [x] Exercised upload, job progress, variant details, IGV, chat, exports and mobile layouts in the browser suite. A separate isolated recording session replayed the saved chat with zero new AI requests and downloaded the PDF without external requests.
- [x] Verified the three chart totals against the saved job. Each displayed a total of 90 variants, matching the table.
- [x] Verified the slide 3 link, the complete 180-second video decode and the identical Desktop copies of the deck, MP4 and report. Checked the research notice on every slide, report page and exported sample PDF page.
- [x] Ran the public sample separately from the offline tests. The initial Groq model returned HTTP 404. The retry used the available benchmark model `openai/gpt-oss-20b` on the confirmed free Groq account, with other providers disabled only in the isolated stack. The project configuration was left unchanged.
- [ ] OpenRouter authenticated as a free account but reported a negative balance. No OpenRouter inference or payment was attempted. Leave it disabled until the balance and daily availability are confirmed.

### Live job and cache

The Groq retry completed with 100 variants, 90 passing quality control and 12 model requests. The verifier accepted 13 of 16 claims. A separate read-only check passed for all 13. The report contained 10 distinct source IDs, all from the approved set. The isolated cache held 11 model responses.

The new database had very little local ClinVar coverage and two model replies were truncated. Use the pre-computed job for the talk. The live run demonstrates provider connectivity and report generation, with different inputs to ranking from the evaluation snapshot.


### Checks before presenting

- [ ] On the actual presentation laptop, follow [the setup guide](../../README.md#demo-day-works-without-internet) while online. Verify Docker, the public sample, the saved login, the display and local video playback. Repeat the walkthrough with Wi-Fi off. Use `docker compose up -d` for an offline restart after building.
- [ ] Confirm free-provider access, model availability and remaining daily quota on the day. Stay on the saved path if an account is blocked. Never buy credits.
- [ ] If showing an online run, check the local ClinVar snapshot, run the public sample immediately beforehand and inspect its warnings, citations and cache. January 1 usage cannot establish January 19 quota or cache freshness.
- [ ] Record all three rehearsals above. Send the two independent 50-claim rating sheets for scoring only after both reviewers have finished. Keep the support measure open until then.

## Verification record

The backend suite passed 1,367 tests with 98.33% coverage. Four optional checks skipped because openpyxl, bcftools and cyvcf2 were unavailable. Starlette emitted a test-client deprecation warning. Ruff passed. The clean frontend install passed typechecking, lint, 81 unit tests and the production build. npm flagged the pinned ESLint version as deprecated. All nine Playwright tests passed.

The test stacks used fixtures. Only the separate public demonstration contacted live services. The recorded evaluation remains the source for all report metrics.
