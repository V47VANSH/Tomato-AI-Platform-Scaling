import "server-only";

/**
 * Where the other parts are. Only the server side of the console knows it, and it is read when it is needed and not
 * during the build: the same image runs everywhere.
 */
export const settings = {
  get controlPlane() {
    return readAddress("CONTROL_PLANE_URL");
  },
  get gateway() {
    return readAddress("GATEWAY_URL");
  },
  /** The same gateway as the teams' programs reach it. We only show it, in the code they can copy. */
  get publicGateway() {
    return readAddress("GATEWAY_PUBLIC_URL");
  },
  /** This console as browsers reach it. */
  get publicConsole() {
    return readAddress("CONSOLE_PUBLIC_URL");
  },
  get loginService() {
    return readAddress("SUPABASE_URL");
  },
  /** False on a computer where nobody has set one up yet, such as right after cloning the repository. */
  get hasLoginService() {
    return !!process.env.SUPABASE_URL;
  },
  /** Supabase's public key. It says which project we mean, and allows nothing by itself. */
  get loginKey() {
    return read("SUPABASE_PUBLISHABLE_KEY");
  },
  /** The accounts behind the two buttons for visitors on the sign-in page. Null: there are no such buttons. */
  get visitors() {
    const [platform, team] = (process.env.TOMATO_VISITOR_EMAILS ?? "").split(",").map((email) => email.trim());
    const password = process.env.TOMATO_VISITOR_PASSWORD;
    return platform && team && password ? { emails: { platform, team }, password } : null;
  },
  /** What else visitors should know about this installation, such as what happens to their changes. */
  get visitorNote() {
    return process.env.TOMATO_VISITOR_NOTE ?? "";
  },
  /** Where the test logins of this installation are written down, for whoever should try it. Empty: it has none. */
  get testLoginsAt() {
    return process.env.TOMATO_TEST_LOGINS_URL ?? "";
  },
  /** False where nobody has set up the chat for customers (docs/decisions/0067). */
  get hasSupportChat() {
    return !!process.env.TOMATO_SUPPORT_KEY;
  },
  /** With it the chat asks the platform, as every other app does. */
  get supportKey() {
    return read("TOMATO_SUPPORT_KEY");
  },
  /** The name of the agent that answers there. */
  get supportAgent() {
    return read("TOMATO_SUPPORT_AGENT");
  },
};

function readAddress(name: string): string {
  return read(name).replace(/\/$/, ""); // "http://control-plane:8000/" and the same without its end mean one thing
}

function read(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set. The file .env.example says what it is.`);
  return value;
}
