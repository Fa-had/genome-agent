# frontend/

Next.js 16 (App Router) + Tailwind 4 + TypeScript. Built from the design in `Genome_Agent_Frontend.zip`
(23 screens). Owner: Mehedi (backup: Fahad).

## Commands
```
npm ci
npm run dev          # http://localhost:3000, /api/* is forwarded to http://localhost:8000
npm run typecheck    # generates route types, then tsc
npm run lint
npm run test:unit    # Node's built-in runner: lib/*.test.mts (the FASTA aligner)
npm run gen:types    # regenerate lib/api/types.ts from the running API (http://localhost:8000/api/openapi.json)
```
Run `gen:types` after every API change and commit `lib/api/types.ts`. Never edit it by hand.

## Pages
| Route | Page | Data |
|---|---|---|
| `/login`, `/register` | Auth (split layout) | real API |
| `/` | Dashboard, empty state, "Run demo job" | real API |
| `/analyses/new` | Upload with progress, QC settings, privacy checkbox, upload errors | real API |
| `/jobs/[id]` | Queued, running (live pipeline + log, cancel), failed (retry) | real API, polls `/events` every 2 s |
| `/jobs/[id]/summary` | Stats, charts, top candidates | job counts real, rest **preview** |
| `/jobs/[id]/variants` | Table, filters, detail drawer with genome view (IGV.js, DNA from our API only) | real API |
| `/jobs/[id]/chat` | Chat | real API, answers are streamed |
| `/jobs/[id]/report` | Report | real report, Markdown and PDF download |
| `/fasta` | FASTA compare | runs in the browser (preview aligner, up to 2,000 bp) |

## Rules
- Call the API only through `lib/api/client.ts` (typed, same-origin, sends the httpOnly cookie).
- The browser uses `/api/*`; `next.config.ts` rewrites it to the API. `API_INTERNAL_URL` is read at BUILD time
  (the Docker build sets `http://api:8000`). `experimental.proxyClientMaxBodySize` is 60 MB on purpose: without it
  Next cuts proxied uploads at 10 MB.
- "Research use only" must be on every screen, crash pages included (X-09). Use `<Disclaimer />` from
  `components/disclaimer.tsx`; the wording lives only in `components/disclaimer-text.ts`.
- Fonts are self-hosted (`@fontsource`), so builds and the offline demo work without internet.
- Next.js 16 is newer than most tools know. If unsure about an API, read ONE file in `node_modules/next/dist/docs/`.
- Hooks that read the URL (`usePathname`, `useSearchParams`, `useParams`) must sit inside a `<Suspense>` (see `app/(app)/layout.tsx`).
- A `useEffect` callback must return nothing or a cleanup function. Use a block body: `useEffect(() => { ... }, [])`.
- Colors and spacing follow the Tailwind palette used by the design (teal-700 primary, slate neutrals).
- The design's Admin screens are NOT built: there is no admin backend (see docs/HANDOFF.md).
