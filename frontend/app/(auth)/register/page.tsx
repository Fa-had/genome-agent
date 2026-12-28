"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { AuthSplit } from "@/components/shell/auth-split";
import { useSession } from "@/components/shell/session";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { api, unwrap } from "@/lib/api/client";
import { describeError } from "@/lib/api/errors";

export default function RegisterPage() {
  const router = useRouter();
  const { user, reload } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const tooShort =
    password.length > 0 && new TextEncoder().encode(password).length < 8;

  useEffect(() => {
    if (user) router.replace("/");
  }, [user, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      unwrap(
        await api.POST("/api/auth/register", { body: { email, password } }),
      );
      await reload();
      router.replace("/");
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  }

  return (
    <AuthSplit
      heading="Free for students, small labs and educators."
      numbered
      points={[
        { title: "Upload a VCF", text: "GRCh37 or GRCh38, up to 50 MB" },
        {
          title: "Get a ranked shortlist",
          text: "Rare and damaging variants first, with papers",
        },
        {
          title: "Read a cited report",
          text: "Every claim checked against its source",
        },
      ]}
      footnote="Public or anonymised data only."
    >
      <h2 className="m-0 text-[28px] font-bold tracking-tight">
        Create your account
      </h2>
      <p className="mb-7 mt-2 text-[15px] text-slate-600">
        Takes less than a minute.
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
          />
        </Field>
        <Field
          label="Password"
          htmlFor="password"
          hint="At least 8 characters."
        >
          <Input
            id="password"
            type="password"
            autoComplete="new-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={tooShort}
          />
        </Field>
        <Checkbox
          id="consent"
          checked={agreed}
          onChange={(e) => setAgreed(e.target.checked)}
          label="I will upload only public or anonymised data, and I understand this tool is for research, not diagnosis."
        />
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
          disabled={busy || !email || password.length < 8 || !agreed}
          className="w-full"
        >
          {busy ? "Creating account…" : "Create account"}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-700">
        Already have an account?{" "}
        <Link href="/login" className="font-medium underline">
          Log in
        </Link>
      </p>
    </AuthSplit>
  );
}
