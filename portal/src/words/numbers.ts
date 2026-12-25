/** How numbers are written. Every page uses these, so the same amount looks the same everywhere. */

const NOTHING = "–"; // there is no number, which is not the same as zero
const MICRO = 1_000_000; // money is kept in millionths of a rupee: one request can cost less than a paisa

const LAKH = 100_000;
const CRORE = 10_000_000;

/** Like "₹0", "₹0.0042", "₹12.50", "₹1,250", "₹1.25 L" (lakh) and "₹1.25 Cr" (crore). */
export function rupees(micro: number | null | undefined): string {
  if (micro === null || micro === undefined) return NOTHING;
  const amount = micro / MICRO;
  if (amount >= CRORE) return `₹${shorten(amount / CRORE)} Cr`;
  if (amount >= LAKH) return `₹${shorten(amount / LAKH)} L`;
  if (amount >= 1000) return `₹${amount.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
  if (amount >= 1 || amount === 0)
    return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: amount ? 2 : 0, maximumFractionDigits: 2 })}`;
  return `₹${amount.toLocaleString("en-IN", { maximumSignificantDigits: 2 })}`;
}

/** Every paisa and less, for one request: "₹0.004215". */
export function exactRupees(micro: number): string {
  return `₹${(micro / MICRO).toLocaleString("en-IN", { maximumFractionDigits: 6 })}`;
}

/** Like "950", "9,999", "12.9K" and "4.2M". */
export function count(number: number | null | undefined): string {
  if (number === null || number === undefined) return NOTHING;
  if (number < 10_000) return number.toLocaleString("en-US");
  if (number < 1_000_000) return `${shorten(number / 1000)}K`;
  if (number < 1_000_000_000) return `${shorten(number / 1_000_000)}M`;
  return `${shorten(number / 1_000_000_000)}B`;
}

/** Like "3.2 ms", "840 ms", "1.24 s" and "2 min 5 s". */
export function duration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return NOTHING;
  if (ms < 10) return `${Number(ms.toFixed(1))} ms`;
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${Number((ms / 1000).toFixed(2))} s`;
  const seconds = Math.round(ms / 1000);
  return `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}

/** A part of a whole, like "0.4%". A little is never shown as nothing, and nearly all never as all. */
export function share(part: number, whole: number): string {
  if (whole === 0) return NOTHING;
  const percent = (100 * part) / whole;
  if (percent > 0 && percent < 0.01) return "<0.01%";
  if (percent > 99.99 && percent < 100) return ">99.99%";
  const digits = percent < 1 || percent > 99 ? 2 : percent < 10 ? 1 : 0;
  return `${Number(percent.toFixed(digits))}%`;
}

/** What somebody typed as an amount: "1,50,000.50" or "₹ 500". Null if it is not one. Never through a float. */
export function readRupees(text: string): number | null {
  const found = /^₹?\s*(\d[\d,]*)(?:\.(\d{1,6}))?$/.exec(text.trim()); // "₹ 1,50,000.50": whole rupees, then a part
  if (!found) return null;
  const whole = Number(found[1]!.replaceAll(",", ""));
  return whole * MICRO + Number((found[2] ?? "").padEnd(6, "0"));
}

const HIGHEST_PRICE = LAKH * MICRO; // the control plane takes no higher one either

/** For a million tokens. Null also if it is higher than any real price: somebody has typed some zeros too many. */
export function readPrice(text: string): number | null {
  const price = readRupees(text);
  return price !== null && price <= HIGHEST_PRICE ? price : null;
}

/** For a field of a form: the same amount as somebody would type it, "150000.5". */
export function typedRupees(micro: number | null | undefined): string {
  return micro === null || micro === undefined ? "" : String(micro / MICRO);
}

function shorten(number: number): string {
  return String(Number(number.toFixed(number < 10 ? 2 : 1)));
}

/** "310 MB", for the size of a database. */
export function size(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "unknown";
  const megabytes = bytes / 1024 ** 2;
  if (megabytes < 1) return "under 1 MB";
  return megabytes < 1024 ? `${Math.round(megabytes)} MB` : `${(megabytes / 1024).toFixed(1)} GB`;
}
