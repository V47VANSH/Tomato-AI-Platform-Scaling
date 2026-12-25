import { CodeCard } from "@/components/code-card";
import type { Question } from "@/gateway/ask";
import { LANGUAGES, writeCode } from "@/words/snippets";

/** The last question as code. Before the first one: what would be sent now. */
export function Code({ gateway, question }: { gateway: string; question: Question }) {
  return (
    <CodeCard
      title="The same in code"
      about="With a key of this team in TOMATO_API_KEY. Any program for OpenAI works: only the address and the key are ours."
      choiceOf="Language"
      versions={Object.fromEntries(LANGUAGES.map((name) => [name, writeCode(name, gateway, question)]))}
    />
  );
}
