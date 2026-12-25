import Link from "next/link";

import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CopyButton } from "@/components/copy-button";
import { PriceSource } from "@/components/price-source";
import { Cell, Row, Table } from "@/components/table";
import type { Model } from "@/control-plane/schema";
import { DATA_LEVELS, writePrice } from "@/words/providers";
import { day } from "@/words/times";

type Parts = { team: string; services: Model[]; gateway: string; mayAsk: boolean };

/** Calls of web services that are no models. A program sends them to our gateway, which adds the company's key. */
export function WebServices({ team, services, gateway, mayAsk }: Parts) {
  return (
    <Card
      title="Web services"
      about="No models, but reached the same way: with a key of this platform, and paid from the same budget. The gateway adds the company's key. A call is sent once and never repeated."
      isFlush
    >
      <Table
        label="Web services"
        columns={[
          "Call",
          "Address for programs",
          "Data up to",
          "Price",
          ...(mayAsk ? [{ name: "Actions", isHidden: true }] : []),
        ]}
      >
        {services.map((service) => {
          const address = `${gateway}/v1/services/${service.name}`;
          return (
            <Row key={service.id}>
              <Cell>
                <Link
                  href={`/teams/${team}/things/${service.id}`}
                  prefetch={false}
                  className="font-mono font-medium underline-offset-4 hover:underline"
                >
                  {service.name}
                </Link>{" "}
                {!service.is_approved && <Badge tone="info">not approved yet, only for this team</Badge>}{" "}
                {!service.is_mine && <Badge tone="warning">not for you yet</Badge>}
                <span className="text-muted block text-xs">{service.upstream_name}</span>
              </Cell>
              <Cell isWide>
                <code className="text-xs break-all">{address}</code> <CopyButton text={address} />
              </Cell>
              <Cell>{DATA_LEVELS[service.data_level].name}</Cell>
              <Cell>
                {writePrice(service.kind, service)}
                <span className="text-muted block text-xs">
                  <PriceSource source={service.price_source}>since {day(service.price_since)}</PriceSource>
                </span>
              </Cell>
              {mayAsk && (
                <Cell>
                  {!service.is_mine && (
                    <div className="flex justify-end">
                      <ButtonLink
                        href={`/teams/${team}/things/${service.id}`}
                        isSmall
                        aria-label={`Ask for access: ${service.name}`}
                      >
                        Ask for access
                      </ButtonLink>
                    </div>
                  )}
                </Cell>
              )}
            </Row>
          );
        })}
      </Table>
    </Card>
  );
}
