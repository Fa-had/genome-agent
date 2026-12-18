"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AuthSplit } from "@/components/shell/auth-split";
import { safeNext, useSession } from "@/components/shell/session";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { api, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";

export default function LoginPage() {
  const router = useRouter();
  const { user, reload } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const next = () =>
    safeNext(new URLSearchParams(window.location.search).get("next"));

  useEffect(() => {
    if (user) router.replace(next());
  }, [user, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      unwrap(await api.POST("/api/auth/login", { body: { email, password } }));
      await reload();
      router.replace(next());
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  }

  return (
    <AuthSplit
      heading={
        <>
          Upload a VCF.
          <br />
          Get a report where every claim has a source.
        </>
      }
      points={[
        {
          text: "Rare and damaging variants ranked first, with gene, effect, gnomAD frequency and ClinVar status",
        },
        {
          text: "Ranked papers for each variant, with PMIDs and short summaries",
        },
        {
          text: "A Citation Verifier drops any claim its source does not support",
        },
      ]}
      footnote="Research use only. Not a medical diagnosis tool. Public or anonymised data only."
    >
      <h2 className="m-0 text-[28px] font-bold tracking-tight">Log in</h2>
      <p className="mb-7 mt-2 text-[15px] text-slate-600">
        Welcome back. Your analyses are waiting.
      </p>
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Field label="Email" htmlFor="email">
          <Input
            id="email"
            type="email"
            autoComplete="email"
            placeholder="you@university.edu"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            aria-invalid={!!error}
          />
        </Field>
        <Field label="Password" htmlFor="password">
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={!!error}
          />
        </Field>
        {error && (
          <p
            role="alert"
            className="m-0 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-900"
          >
            {error}
          </p>
        )}
        <Button
          type="submit"
          disabled={busy || !email || !password}
          className="w-full"
        >
          {busy ? "Logging in…" : "Log in"}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-700">
        No account?{" "}
        <Link href="/register" className="font-medium underline">
          Create one
        </Link>
      </p>
      <p className="mt-4 text-center text-xs text-slate-600">
        Forgot your password? Ask the project admin for a temporary one.
      </p>
    </AuthSplit>
  );
}
