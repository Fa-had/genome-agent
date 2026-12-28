const APP = "http://app.invalid"; // only to resolve a path; nothing is loaded from it

/**
 * Where to go after login: a path inside this app, anything else becomes the dashboard.
 * The URL parser decides, as in the browser: it reads "/\\host" and "/<tab>/host" as another website.
 */
export function safeNext(next: string | null): string {
  if (!next?.startsWith("/")) return "/";
  let url: URL;
  try {
    url = new URL(next, APP);
  } catch {
    return "/";
  }
  // "/.//host" stays on this site here, but its cleaned path "//host" would not.
  if (url.origin !== APP || url.pathname.startsWith("//")) return "/";
  return url.pathname + url.search + url.hash;
}
