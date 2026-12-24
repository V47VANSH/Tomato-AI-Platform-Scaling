import { CopyButton } from "@/components/copy-button";
import { Notice } from "@/components/notice";

/** A key or a password that nobody can look up later: we keep only a fingerprint of it. */
export function Secret({ name, value }: { name: string; value: string }) {
  return (
    <div className="grid gap-3">
      <Notice kind="warning">Copy it now. It is shown this one time, and nobody can look it up later.</Notice>
      <div className="grid gap-1.5">
        <p className="font-medium">{name}</p>
        <div className="border-line bg-raised flex items-center gap-2 rounded-lg border py-1.5 pr-1.5 pl-3">
          <code className="min-w-0 flex-1 font-mono text-xs break-all" data-testid="secret">
            {value}
          </code>
          <CopyButton text={value} />
        </div>
      </div>
    </div>
  );
}
