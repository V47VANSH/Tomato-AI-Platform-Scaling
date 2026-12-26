import Link from "next/link";

import { Badge } from "@/components/badge";
import { Cell, Row, Table } from "@/components/table";
import type { ToolServer } from "@/control-plane/schema";
import { stateOfServer } from "@/words/tools";

type Parts = { label: string; servers: ToolServer[]; team: string; hasOwners?: boolean };

/** Servers with their state, and how many of their tools this person may use. */
export function Servers({ label, servers, team, hasOwners = false }: Parts) {
  return (
    <Table
      label={label}
      columns={[
        "Name",
        ...(hasOwners ? ["Team"] : []),
        "What it is for",
        "State",
        { name: "Tools", isNumber: true },
        { name: "For you", isNumber: true },
      ]}
    >
      {servers.map((server) => {
        const { word, tone } = stateOfServer(server);
        return (
          <Row key={server.id}>
            <Cell>
              <Link
                href={`/teams/${team}/tools/${server.id}`}
                prefetch={false}
                className="font-mono font-medium underline-offset-4 hover:underline"
              >
                {server.name}
              </Link>
              {server.kind !== "remote" && (
                <span className="text-muted block text-xs">
                  {server.kind === "virtual" ? "virtual" : "web service"}
                </span>
              )}
            </Cell>
            {hasOwners && <Cell>{server.team}</Cell>}
            <Cell isWide>
              {server.description}
              {server.url && <span className="text-muted block text-xs break-all">{server.url}</span>}
            </Cell>
            <Cell>
              <Badge tone={tone}>{word}</Badge>
            </Cell>
            <Cell isNumber>{server.tools.length}</Cell>
            <Cell isNumber>{server.tools.filter((tool) => tool.is_mine).length}</Cell>
          </Row>
        );
      })}
    </Table>
  );
}
