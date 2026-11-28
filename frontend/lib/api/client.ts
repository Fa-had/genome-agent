import createClient from "openapi-fetch";

import type { paths } from "./types";

// Typed API client. Same-origin: Next rewrites /api/* to the API container, and the
// httpOnly auth cookie travels with every request. Types come from `npm run gen:types`.
export const api = createClient<paths>({ baseUrl: "", credentials: "include" });
