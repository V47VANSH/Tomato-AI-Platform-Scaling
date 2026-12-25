import { exactRupees } from "@/words/numbers";

type Price = { cache_read_micro_inr_per_mtok?: number | null; cache_write_micro_inr_per_mtok?: number | null };

/** What a provider asks for input that it remembers. Nothing if it asks the same as for the rest. */
export function CachePrice({ price }: { price: Price }) {
  const { cache_read_micro_inr_per_mtok: read, cache_write_micro_inr_per_mtok: write } = price;
  const parts = [
    typeof read === "number" && `${exactRupees(read)} read again`,
    typeof write === "number" && `${exactRupees(write)} remembered`,
  ].filter(Boolean);
  if (parts.length === 0) return null;
  return <span className="text-muted block text-xs">{parts.join(", ")}</span>;
}
