/** Where a price is written. Our own server has no such page. */
export function PriceSource({ source, children }: { source: string; children: React.ReactNode }) {
  if (!source.startsWith("https://")) return children;
  return (
    <a href={source} target="_blank" rel="noreferrer" className="underline underline-offset-2">
      {children}
    </a>
  );
}
