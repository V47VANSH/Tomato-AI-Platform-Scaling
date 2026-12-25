import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone", // one folder with the program and only the libraries it needs, for the image
  poweredByHeader: false,
  // Next.js would otherwise write instructions for AI tools into this folder by itself.
  agentRules: false,
  // The description of a web service can have a million letters. The usual limit is 1 MB for a whole form.
  experimental: { agentUpgrade: false, serverActions: { bodySizeLimit: "3mb" } },
};

export default config;
