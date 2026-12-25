import Link from "next/link";
import type { ComponentProps } from "react";

type Look = "main" | "plain" | "danger" | "quiet";

const LOOKS: Record<Look, string> = {
  main: "bg-accent-fill text-white hover:brightness-110",
  plain: "border border-line bg-surface hover:bg-raised",
  danger: "border border-line bg-surface text-bad hover:bg-bad-soft",
  quiet: "text-muted hover:bg-raised hover:text-ink",
};

export function buttonLook(look: Look, isSmall = false): string {
  const size = isSmall ? "h-7 px-2.5 text-xs" : "h-9 px-3.5 text-sm";
  return `inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg font-medium whitespace-nowrap transition disabled:cursor-not-allowed disabled:opacity-50 ${size} ${LOOKS[look]}`;
}

type Extra = { look?: Look; isSmall?: boolean };

export function Button({ look = "plain", isSmall, className = "", ...rest }: ComponentProps<"button"> & Extra) {
  return <button type="button" className={`${buttonLook(look, isSmall)} ${className}`} {...rest} />;
}

/** Looks like a button and is a link: it leads somewhere and changes nothing. */
export function ButtonLink({ look = "plain", isSmall, className = "", ...rest }: ComponentProps<typeof Link> & Extra) {
  return <Link prefetch={false} className={`${buttonLook(look, isSmall)} ${className}`} {...rest} />;
}
