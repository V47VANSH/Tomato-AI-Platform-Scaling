import "server-only";

import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";

/** All servers that this team knows, sorted by whose they are. The Platform team also sees those of all others. */
export async function readServers(id: string) {
  const api = await controlPlane();
  const [{ team, permissions }, platform, servers] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/tool-servers", { params: { path: { team_id: id } } })),
  ]);
  const seesAll = team.is_platform && platform.has("platform.settings.read");
  const all = seesAll ? await look(api.GET("/api/platform/tool-servers")) : [];
  return {
    team,
    mayPrepare: new Rights(permissions).has("tools.prepare"),
    servers,
    ours: servers.filter((server) => server.is_ours),
    known: servers.filter((server) => !server.is_ours),
    hidden: all.filter((server) => !servers.some((one) => one.id === server.id)),
  };
}
