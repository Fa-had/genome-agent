import type { NextConfig } from "next";

// The browser always calls /api/* on its own origin and Next forwards it to the API container.
// That keeps the httpOnly auth cookie same-origin (no CORS). Read at BUILD time: the Docker
// build passes API_INTERNAL_URL=http://api:8000; for `npm run dev` the default is localhost:8000.
const apiUrl = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: {
    // Next buffers a proxied request body and cuts it at 10 MB by default. Uploads may be up to
    // 50 MB (FR-01), so allow a little more; the API enforces the exact limit and answers 413.
    proxyClientMaxBodySize: "60mb",
    // Next gives up after 30 s by default. Checking the largest allowed file takes longer than that,
    // and the user would see "Something went wrong" instead of the API's answer.
    proxyTimeout: 300_000,
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
