import Link from "next/link";

type Option = { name: string; href: string; isChosen: boolean };

/** A few choices of which one is active, such as the time of a report. They are links, so the address says what is shown. */
export function Choices({ label, options }: { label: string; options: Option[] }) {
  return (
    <nav aria-label={label} className="border-line bg-surface flex w-fit flex-wrap rounded-lg border p-0.5">
      {options.map(({ name, href, isChosen }) => (
        <Link
          key={name}
          href={href}
          prefetch={false}
          scroll={false}
          aria-current={isChosen ? "true" : undefined}
          className={`flex h-7 items-center rounded-md px-2.5 text-xs font-medium whitespace-nowrap ${
            isChosen ? "bg-accent-soft text-accent" : "text-muted hover:text-ink"
          }`}
        >
          {name}
        </Link>
      ))}
    </nav>
  );
}
