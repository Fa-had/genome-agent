# frontend/

<<<<<<< HEAD
Next.js 16 (App Router) + Tailwind 4 + shadcn/ui, TypeScript.
=======
Next.js 16 (App Router) + Tailwind 4 + TypeScript. Built from the design in `Genome_Agent_Frontend.zip`
(23 screens). Owner: Mehedi (backup: Fahad).
>>>>>>> b78135c74366540bc1a202f6e8c5bab2fe83fff8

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
| `/jobs/[id]` | Queued, running (live pipeline + log), failed (retry) | real API, polls `/events` every 2 s |
| `/jobs/[id]/summary` | Stats, charts, top candidates | job counts real, rest **preview** |
| `/jobs/[id]/variants` | Table, filters, detail drawer | **preview** |
| `/jobs/[id]/chat` | Chat | **preview** (canned answers) |
| `/jobs/[id]/report` | Report | real Markdown (placeholder report) |
| `/fasta` | FASTA compare | runs in the browser (preview aligner, up to 2,000 bp) |

**Preview data** lives in `lib/mock/`. Every screen that uses it shows a banner saying so. When the real
endpoint exists, replace the mock import with a call through `lib/api/client.ts` and delete the banner.

## Rules
- Call the API only through `lib/api/client.ts` (typed, same-origin, sends the httpOnly cookie).
- The browser uses `/api/*`; `next.config.ts` rewrites it to the API. `API_INTERNAL_URL` is read at BUILD time
  (the Docker build sets `http://api:8000`). `experimental.proxyClientMaxBodySize` is 60 MB on purpose: without it
  Next cuts proxied uploads at 10 MB.
- "Research use only" is in the app footer and the login panel (X-09). Keep it on every screen.
- Fonts are self-hosted (`@fontsource`), so builds and the offline demo work without internet.
- Next.js 16 is newer than most tools know. If unsure about an API, read ONE file in `node_modules/next/dist/docs/`.
- Hooks that read the URL (`usePathname`, `useSearchParams`, `useParams`) must sit inside a `<Suspense>` (see `app/(app)/layout.tsx`).
- A `useEffect` callback must return nothing or a cleanup function. Use a block body: `useEffect(() => { ... }, [])`.
- Colors and spacing follow the Tailwind palette used by the design (teal-700 primary, slate neutrals).
- The design's Admin screens are NOT built: there is no admin backend (see docs/HANDOFF.md).
