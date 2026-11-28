# frontend/

**Owner:** Mehedi (backup: Fahad). Next.js 16 (App Router) + Tailwind 4 + shadcn/ui, TypeScript.

## Commands

```
npm install
npm run dev          # http://localhost:3000, forwards /api/* to http://localhost:8000
npm run typecheck
npm run lint
npm run gen:types    # regenerates lib/api/types.ts from the running API (http://localhost:8000/api/openapi.json)
npx shadcn@latest add table tabs dialog   # add UI components when needed
```

Run `npm run gen:types` after every API change and commit `lib/api/types.ts`. Never edit it by hand.

## Rules

- Call the API only through `lib/api/client.ts` (typed, same-origin, sends the auth cookie).
- The browser uses `/api/*`; `next.config.ts` rewrites it to the API container. `API_INTERNAL_URL` is read at build time (the Docker build sets `http://api:8000`).
- The "Research use only" disclaimer lives in `app/layout.tsx` and must stay on every screen (X-09).
- Fonts come from the `geist` package (no Google Fonts), so builds and the offline demo work without internet.
- This is a very new Next.js version. If unsure about an API, read the matching file in `node_modules/next/dist/docs/` instead of guessing (see also `AGENTS.md`).

## Layout

`app/` pages · `components/` app components · `components/ui/` shadcn components · `lib/api/` typed client and generated types · `public/` static files

## Pages to build (ClickUp)

Upload and progress T-13 · variant table T-19 · charts T-23 · drawer T-28 · chat T-31 · report F-03 · IGV T-35.
