import Link from "next/link";

type Choice = { id: string; name: string; about: string };

/** Servers as cards. Each one leads to the form for it. */
export function ChoiceOfServer({ team, choices }: { team: string; choices: Choice[] }) {
  return (
    <ul className="grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-3">
      {choices.map(({ id, name, about }) => (
        <li key={id}>
          <Link
            href={`/teams/${team}/tools/new?kind=${id}`}
            prefetch={false}
            className="border-line bg-surface hover:border-accent block h-full rounded-xl border px-4 py-3"
          >
            <span className="font-medium">{name}</span>
            <span className="text-muted block text-xs">{about}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
