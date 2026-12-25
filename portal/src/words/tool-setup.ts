/** What somebody pastes into a program, so that its model can use the tools behind an address of ours. */

import type { DataLevel } from "@/words/providers";

const asFile = (content: object) => JSON.stringify(content, null, 2);

/** What a program has to do if the answers are sensitive. Then the gateway knows which models may read them. */
export function adviceFor(level: DataLevel | null): string {
  if (level !== "confidential" && level !== "restricted") return "";
  return ` Its answers are ${level}. Please send a name for each conversation in the header X-Tomato-Session, to this address and to the models: only those that may read such data get them.`;
}

/** The key itself is in none of them. Each program has its own way to ask for it, or to read it from the environment. */
export function writeSetup(name: string, address: string): Record<string, string> {
  return {
    "Claude Code": [
      `claude mcp add --transport http ${name} ${address} \\`,
      `  --header "Authorization: Bearer $TOMATO_API_KEY"`,
    ].join("\n"),
    // .cursor/mcp.json
    Cursor: asFile({
      mcpServers: { [name]: { url: address, headers: { Authorization: "Bearer ${env:TOMATO_API_KEY}" } } },
    }),
    // .vscode/mcp.json
    "VS Code": asFile({
      inputs: [{ type: "promptString", id: "tomato-key", description: "Key of the AI gateway", password: true }],
      servers: { [name]: { type: "http", url: address, headers: { Authorization: "Bearer ${input:tomato-key}" } } },
    }),
    Python: [
      "import asyncio, os",
      "",
      "from mcp import Client  # pip install mcp, version 2",
      "from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client",
      "",
      "async def main():",
      '    headers = {"Authorization": f"Bearer {os.environ[\'TOMATO_API_KEY\']}"}',
      "    async with create_mcp_http_client(headers=headers) as http:",
      `        server = streamable_http_client(${JSON.stringify(address)}, http_client=http)`,
      "        async with Client(server) as client:",
      "            for tool in (await client.list_tools()).tools:",
      "                print(tool.name, tool.description)",
      "",
      "asyncio.run(main())",
    ].join("\n"),
  };
}
