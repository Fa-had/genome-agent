import { Check } from "lucide-react";

import { Disclaimer } from "@/components/disclaimer";
import { LogoMark } from "@/components/shell/logo";

/** Left teal panel + right form, shared by Log in and Register. */
export function AuthSplit({
  heading,
  points,
  numbered = false,
  footnote,
  children,
}: {
  heading: React.ReactNode;
  points: { title?: string; text: string }[];
  numbered?: boolean;
  footnote?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <aside className="flex flex-col justify-between bg-teal-900 px-10 py-10 text-white lg:px-[72px]">
        <div className="flex items-center gap-2.5">
          <LogoMark color="#5EEAD4" />
          <span className="text-base font-semibold">Genome Agent</span>
        </div>
        <div className="my-12 max-w-[520px]">
          <h1 className="m-0 text-[40px] font-bold leading-[1.15] tracking-tight">
            {heading}
          </h1>
          <ul className="mt-8 flex list-none flex-col gap-4 p-0">
            {points.map((p, i) => (
              <li
                key={i}
                className="flex items-start gap-3.5 text-[15px] leading-snug text-teal-50"
              >
                {numbered ? (
                  <span className="flex size-6 flex-none items-center justify-center rounded-full bg-teal-800 text-xs font-semibold text-teal-100">
                    {i + 1}
                  </span>
                ) : (
                  <Check
                    className="mt-0.5 size-5 flex-none text-teal-300"
                    aria-hidden
                  />
                )}
                <span>
                  {p.title && (
                    <strong className="block font-semibold text-white">
                      {p.title}
                    </strong>
                  )}
                  {p.text}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <p className="m-0 text-xs text-teal-200">
          <Disclaimer /> {footnote}
        </p>
      </aside>
      <main className="flex items-center justify-center bg-white px-8 py-12">
        <div className="w-full max-w-[400px]">{children}</div>
      </main>
    </div>
  );
}
