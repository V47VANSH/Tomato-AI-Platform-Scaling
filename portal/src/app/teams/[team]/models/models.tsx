import Link from "next/link";

import { ConnectionTest } from "@/app/teams/[team]/models/connection-test";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { PriceSource } from "@/components/price-source";
import { Cell, Row, Table } from "@/components/table";
import type { Model } from "@/control-plane/schema";
import { count, rupees } from "@/words/numbers";
import { DATA_LEVELS, MODEL_KINDS } from "@/words/providers";
import { day } from "@/words/times";

/** What this team can ask. Everybody sees the prices, because every request is paid from their budget. */
export function Models({ team, models, mayAsk }: { team: string; models: Model[]; mayAsk: boolean }) {
  return (
    <Card
      title="Models"
      about="A caller writes the name of a model, or better of a virtual model. Prices are for a million tokens. The name leads to who may use it."
      isFlush
    >
      {models.length === 0 ? (
        <NothingHere title="No model is switched on for this team" />
      ) : (
        <Table
          label="Models"
          columns={[
            "Model",
            "Can do",
            { name: "Longest input", isNumber: true },
            "Data up to",
            { name: "Quality", isNumber: true },
            { name: "Read", isNumber: true },
            { name: "Written", isNumber: true },
            ...(mayAsk ? [{ name: "Actions", isHidden: true }] : []),
          ]}
        >
          {models.map((model) => (
            <Row key={model.id}>
              <Cell>
                <Link
                  href={`/teams/${team}/things/${model.id}`}
                  prefetch={false}
                  className="font-mono font-medium underline-offset-4 hover:underline"
                >
                  {model.name}
                </Link>{" "}
                {!model.is_approved && <Badge tone="info">not approved yet, only for this team</Badge>}{" "}
                {!model.is_mine && <Badge tone="warning">not for you yet</Badge>}{" "}
                {model.is_slow && <Badge tone="warning">slow</Badge>}
                <span className="text-muted block text-xs">{model.provider}</span>
              </Cell>
              <Cell>
                <Abilities model={model} />
              </Cell>
              <Cell isNumber>{count(model.context_window)}</Cell>
              <Cell>{DATA_LEVELS[model.data_level].name}</Cell>
              <Cell isNumber>{model.quality ?? <span className="text-muted">not measured</span>}</Cell>
              <Cell isNumber>{rupees(model.input_micro_inr_per_mtok)}</Cell>
              <Cell isNumber>
                {rupees(model.output_micro_inr_per_mtok)}
                <span className="text-muted block text-xs">
                  <PriceSource source={model.price_source}>since {day(model.price_since)}</PriceSource>
                </span>
              </Cell>
              {mayAsk && (
                <Cell>
                  {model.is_mine && model.kind !== "service" && (
                    <ConnectionTest
                      team={team}
                      model={model.name}
                      kind={model.kind}
                      beside={
                        model.kind === "chat" && (
                          <ButtonLink
                            href={`/teams/${team}/playground?model=${encodeURIComponent(model.name)}`}
                            isSmall
                            aria-label={`Try it: ${model.name}`}
                          >
                            Try it
                          </ButtonLink>
                        )
                      }
                    />
                  )}
                  {!model.is_mine && (
                    <div className="flex justify-end">
                      <ButtonLink
                        href={`/teams/${team}/things/${model.id}`}
                        isSmall
                        aria-label={`Ask for access: ${model.name}`}
                      >
                        Ask for access
                      </ButtonLink>
                    </div>
                  )}
                </Cell>
              )}
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function Abilities({ model }: { model: Model }) {
  if (model.kind !== "chat") return <Badge>{MODEL_KINDS[model.kind].name}</Badge>;
  if (!model.supports_tools && !model.supports_json_schema) return <span className="text-muted">plain answers</span>;
  return (
    <span className="flex gap-1">
      {model.supports_tools && <Badge>tools</Badge>}
      {model.supports_json_schema && <Badge>JSON form</Badge>}
    </span>
  );
}
