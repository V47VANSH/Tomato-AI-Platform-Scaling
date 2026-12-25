import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";
import prettier from "eslint-config-prettier/flat";

// Next.js loads the page behind each link that comes into view. One page would ask the control plane for ten others.
const noPageInAdvance = {
  selector: "JSXOpeningElement[name.name='Link']:not(:has(JSXAttribute[name.name='prefetch']))",
  message: "Write prefetch={false}, so that a page is loaded when somebody clicks, and not before.",
};

const rules = [
  { ignores: [".next/", "next-env.d.ts", "src/control-plane/schema.d.ts", "playwright-report/", "test-results/"] },
  ...nextVitals,
  ...nextTypescript,
  { files: ["e2e/**"], rules: { "react-hooks/rules-of-hooks": "off" } }, // Playwright has a "use" of its own
  { rules: { "no-restricted-syntax": ["error", noPageInAdvance] } },
  prettier, // last: how the code looks is Prettier's job alone
];

export default rules;
