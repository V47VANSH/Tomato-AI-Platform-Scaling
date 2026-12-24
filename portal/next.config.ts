import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone", // one folder with the program and only the libraries it needs, for the image
  poweredByHeader: false,
  // Next.js would otherwise write instructions for AI tools into this folder by itself.
  agentRules: false,
  experimental: { agentUpgrade: false },
};

export default config;
