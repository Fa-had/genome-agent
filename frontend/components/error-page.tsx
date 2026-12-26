import { Button, LinkButton } from "@/components/ui/button";
import { errorPageFor } from "@/lib/api/errors";

const COPY = {
  404: {
    code: "404 · NOT_FOUND",
    title: "We could not find that page",
    text: "The page may have moved, or the analysis may have been deleted. Uploaded files are removed after 7 days.",
  },
  // Seen only for a moment: the session provider opens the login page.
  401: {
    code: "401 · NOT_AUTHENTICATED",
    title: "Your session ended",
    text: "Log in again to continue.",
  },
  403: {
    code: "403 · NOT_OWNER",
    title: "This analysis belongs to another account",
    text: "You can only open your own analyses. If you were sent a link, ask the owner to download the report for you.",
  },
  0: {
    code: "OFFLINE",
    title: "We could not reach the server",
    text: "Check your connection and try again. Your analyses are safe.",
  },
  500: {
    code: "SERVER_ERROR",
    title: "We could not load the analysis",
    text: "The server returned an error. Try again in a moment.",
  },
  crash: {
    code: "PAGE_ERROR",
    title: "Something went wrong on this page",
    text: "Try again. If it keeps happening, reload the page.",
  },
} as const;

export function ErrorPage({
  status = 404,
  onRetry,
}: {
  status?: number | "crash";
  onRetry?: () => void;
}) {
  const c = COPY[status === "crash" ? status : errorPageFor(status)];
  return (
    <main className="mx-auto flex w-full max-w-140 flex-1 flex-col items-start justify-center gap-4 px-8 py-20">
      <p className="m-0 font-mono text-[13px] font-medium text-slate-600">
        {c.code}
      </p>
      <h1 className="m-0 text-[32px] font-bold tracking-tight">{c.title}</h1>
      <p className="m-0 text-[15px] leading-relaxed text-slate-700">{c.text}</p>
      <div className="mt-2 flex flex-wrap gap-3">
        {onRetry && <Button onClick={onRetry}>Try again</Button>}
        <LinkButton href="/">Back to dashboard</LinkButton>
        <LinkButton href="/analyses/new" variant="outline">
          New analysis
        </LinkButton>
      </div>
    </main>
  );
}
