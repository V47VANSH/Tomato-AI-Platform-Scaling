import { settings } from "@/settings";

export const dynamic = "force-dynamic";

/** Tells a tool server who asks when somebody signs in there. The address of this page is our name (client id). */
export function GET() {
  const us = settings.publicConsole;
  return Response.json({
    client_id: `${us}/tools/about-us.json`,
    client_name: "Tomato AI gateway",
    client_uri: us,
    redirect_uris: [`${us}/tools/signed-in`],
    grant_types: ["authorization_code", "refresh_token"],
    response_types: ["code"],
    token_endpoint_auth_method: "none",
  });
}
