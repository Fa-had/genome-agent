export function LogoMark({
  size = 28,
  color = "#0F766E",
}: {
  size?: number;
  color?: string;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke={color}
      strokeWidth="2"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M7 2c0 7 10 7 10 10s-10 3-10 10" />
      <path d="M17 2c0 7-10 7-10 10s10 3 10 10" />
      <path d="M8 6h8M8 18h8" />
    </svg>
  );
}
