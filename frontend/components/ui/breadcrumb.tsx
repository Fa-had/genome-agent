import Link from "next/link";

export function Breadcrumb({
  items,
}: {
  items: { label: string; href?: string }[];
}) {
  return (
    <nav aria-label="Breadcrumb" className="text-[13px] text-slate-600">
      {items.map((it, i) => (
        <span key={i}>
          {i > 0 && " / "}
          {it.href ? (
            <Link href={it.href} className="underline">
              {it.label}
            </Link>
          ) : (
            <span aria-current="page">{it.label}</span>
          )}
        </span>
      ))}
    </nav>
  );
}
