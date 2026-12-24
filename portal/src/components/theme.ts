/** Light or dark. Without a choice the system of the person decides, so nothing is written on the page. */

export const THEME_COOKIE = "tomato-theme";

export type Theme = "light" | "dark" | undefined;

export function readTheme(text: string | undefined): Theme {
  return text === "light" || text === "dark" ? text : undefined;
}
