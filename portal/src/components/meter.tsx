/** How much of a limit is used. It turns yellow at 75% and red at 100%, as the alerts do. Without a limit: no bar. */
export function Meter({ used, limit }: { used: number; limit: number | null }) {
  if (limit === null) return null;
  const share = limit > 0 ? used / limit : 1; // a limit of zero allows nothing, so it is used up
  const color = share >= 1 ? "var(--chart-bad)" : share >= 0.75 ? "var(--warning)" : "var(--chart)";
  return (
    <svg
      viewBox="0 0 100 6"
      preserveAspectRatio="none"
      className="h-1.5 w-full min-w-28 rounded-full"
      aria-hidden="true"
    >
      <rect width="100" height="6" fill="var(--raised)" />
      <rect width={Math.min(100, 100 * share)} height="6" fill={color} />
    </svg>
  );
}
