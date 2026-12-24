/** @type {import("prettier").Config} */
const config = {
  printWidth: 120, // as in the Python code
  plugins: ["prettier-plugin-tailwindcss"], // sorts class names, so that the same look is always written the same way
};

export default config;
