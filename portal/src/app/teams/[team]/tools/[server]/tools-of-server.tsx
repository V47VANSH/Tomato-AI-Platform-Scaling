import { markTool } from "@/app/teams/[team]/tools/actions";
import type { May } from "@/app/teams/[team]/tools/[server]/server-actions";
import { TryTool } from "@/app/teams/[team]/tools/[server]/try-tool";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { ToolInServer, ToolServer } from "@/control-plane/schema";
import { EFFECTS, exampleOf, stateOfTool, works, writeCall } from "@/words/tools";

type Parts = { server: ToolServer; team: string; may: May };

export function ToolsOfServer({ server, team, may }: Parts) {
  const isVirtual = server.kind === "virtual";
  return (
    <Card
      title="Tools"
      about={
        isVirtual
          ? "Whoever may use this virtual MCP server gets all of them."
          : "Who may use a tool is decided for each one, or for the whole server at once."
      }
      isFlush
    >
      {server.tools.length === 0 ? (
        <NothingHere title="No tool yet">It has not told us what it can do.</NothingHere>
      ) : (
        <Table
          label={`Tools of ${server.name}`}
          columns={["Name", "What it does", "In the world", "State", { name: "Actions", isHidden: true }]}
        >
          {server.tools.map((tool) => (
            <Row key={tool.name}>
              <Cell>
                <code className="font-medium">{tool.name}</code>
              </Cell>
              <Cell isWide>
                <span className="line-clamp-3 max-w-xl">{tool.own_description ?? tool.description}</span>
                {tool.call && <code className="text-muted block text-xs">{writeCall(tool.call)}</code>}
              </Cell>
              <Cell>
                <Effect tool={tool} />
              </Cell>
              <Cell>
                <State tool={tool} />
              </Cell>
              <Cell>
                <div className="flex justify-end gap-1">
                  {tool.is_mine && works(tool) && server.enabled && (
                    <TryTool
                      team={team}
                      server={server.name}
                      tool={tool.name}
                      example={exampleOf(tool.input_schema)}
                      changesSomething={tool.effect !== "read"}
                    />
                  )}
                  {may.prepare && !isVirtual && !tool.is_gone && <ChangeTool server={server} tool={tool} />}
                  {server.is_ours && !isVirtual && (
                    <ButtonLink href={`/teams/${team}/things/${tool.id}`} isSmall>
                      Access
                    </ButtonLink>
                  )}
                </div>
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function Effect({ tool }: { tool: ToolInServer }) {
  if (!tool.effect) return "–"; // this team does not see the tool behind the name
  const { name, tone } = EFFECTS[tool.effect];
  return (
    <span className="inline-flex flex-wrap gap-1">
      <Badge tone={tone}>{name}</Badge>
      {tool.needs_approval && <Badge tone="info">a person is asked</Badge>}
    </span>
  );
}

function State({ tool }: { tool: ToolInServer }) {
  const { word, tone } = stateOfTool(tool);
  return (
    <span className="inline-flex flex-wrap gap-1">
      <Badge tone={tone}>{word}</Badge>
      {works(tool) && !tool.is_mine && <Badge>not for you</Badge>}
    </span>
  );
}

function ChangeTool({ server, tool }: { server: ToolServer; tool: ToolInServer }) {
  const path = { team_id: server.team_id, server_id: server.id };
  return (
    <FormDialog
      open="Change"
      of={tool.name}
      isSmall
      title={`Change ${tool.name}`}
      about="What makes it stricter counts at once. For anything looser, and for other words, somebody has to approve it again."
      change={markTool.bind(null, path, tool.id)}
      submit="Save"
    >
      <CheckBox label="On" name="enabled" defaultChecked={tool.enabled} />
      <Choice
        label="What a call does"
        name="effect"
        defaultValue={tool.effect ?? "unknown"}
        hint={`The server says: ${EFFECTS[tool.says_effect ?? "unknown"].about.toLowerCase()}. Please check that it is true.`}
      >
        {Object.entries(EFFECTS).map(([effect, { about }]) => (
          <option key={effect} value={effect}>
            {about}
          </option>
        ))}
      </Choice>
      <CheckBox
        label="A person has to approve each call"
        name="needs_approval"
        defaultChecked={tool.needs_approval}
        hint="Before it is sent, and with exactly these values."
      />
      <TextArea
        label="Our own words for the model"
        name="own_description"
        rows={4}
        maxLength={4000}
        defaultValue={tool.own_description ?? ""}
        placeholder={tool.description}
        hint="When to use it, and when not. Empty: the words of the server."
      />
    </FormDialog>
  );
}
