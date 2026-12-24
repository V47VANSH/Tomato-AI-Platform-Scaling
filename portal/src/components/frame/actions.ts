"use server";

import { cookies } from "next/headers";

import { readTheme, THEME_COOKIE } from "@/components/theme";

const A_YEAR = 365 * 24 * 60 * 60; // in seconds

export async function chooseTheme(form: FormData): Promise<void> {
  const theme = readTheme(String(form.get("theme") ?? ""));
  const jar = await cookies();
  if (theme) jar.set(THEME_COOKIE, theme, { maxAge: A_YEAR, sameSite: "lax", httpOnly: true, path: "/" });
  else jar.delete(THEME_COOKIE);
}
