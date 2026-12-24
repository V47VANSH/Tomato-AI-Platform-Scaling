import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { Notice } from "@/components/notice";
import { readRefusal } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readMessages } from "@/words/messages";

type Parts = { path: { team_id: string; request_id: string }; mayRead: boolean; wantsText: boolean };

/** The text of a request. It is asked for only when somebody wants to read it, because that is written down. */
export async function Conversation({ path, mayRead, wantsText }: Parts) {
  if (!mayRead) {
    return (
      <Card title="Messages">
        <p className="text-muted">
          Only members of this team whose role includes “Read the text of messages in traces” can read them.
        </p>
      </Card>
    );
  }
  if (!wantsText) {
    return (
      <Card
        title="Messages"
        about="Personal data was taken out before they were kept. Whoever reads them is written down in the audit log."
      >
        <ButtonLink href={`/teams/${path.team_id}/traces/${path.request_id}?text=1`} prefetch={false} scroll={false}>
          Read the messages
        </ButtonLink>
      </Card>
    );
  }

  const address = "/api/teams/{team_id}/requests/{request_id}/text" as const;
  const { data, error } = await (await controlPlane()).GET(address, { params: { path } });
  return (
    <Card title="Messages">
      {data ? <Messages of={data} /> : <Notice kind="warning">{readRefusal(error).detail}</Notice>}
    </Card>
  );
}

function Messages({ of: text }: { of: { request?: unknown; response?: unknown } }) {
  return (
    <div className="grid gap-4">
      <ol className="grid gap-3">
        {readMessages(text).map(({ who, words }, place) => (
          <li key={place} className="border-line rounded-lg border">
            <p className="border-line text-muted border-b px-3 py-1.5 text-xs font-medium">{who}</p>
            <p className="max-h-96 overflow-y-auto px-3 py-2 break-words whitespace-pre-wrap">{words}</p>
          </li>
        ))}
      </ol>
      <details>
        <summary className="text-muted hover:text-ink w-fit rounded text-xs">Show everything as it was kept</summary>
        <pre className="bg-raised mt-2 max-h-96 overflow-auto rounded-lg p-3 font-mono text-xs">
          {JSON.stringify(text, null, 2)}
        </pre>
      </details>
    </div>
  );
}
