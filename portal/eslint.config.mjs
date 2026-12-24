import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";
import prettier from "eslint-config-prettier/flat";

const rules = [
  { ignores: [".next/", "next-env.d.ts", "src/control-plane/schema.d.ts", "playwright-report/", "test-results/"] },
  ...nextVitals,
  ...nextTypescript,
  { files: ["e2e/**"], rules: { "react-hooks/rules-of-hooks": "off" } }, // Playwright has a "use" of its own
  prettier, // last: how the code looks is Prettier's job alone
];

export default rules;
