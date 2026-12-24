/** How times are written. Always in India's time, because days and months of the budgets begin there at midnight. */

const ZONE = "Asia/Kolkata";

const MOMENT = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, dateStyle: "medium", timeStyle: "medium" });
const DAY = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, day: "numeric", month: "short", year: "numeric" });
const SHORT_DAY = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, day: "numeric", month: "short" });
const CLOCK = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, hour: "2-digit", minute: "2-digit" });
const EXACT_CLOCK = new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, timeStyle: "medium" });

/** "25 Dec 2026, 14:05:09" */
export function moment(time: string): string {
  return MOMENT.format(new Date(time));
}

/** "25 Dec 2026" */
export function day(time: string): string {
  return DAY.format(new Date(time));
}

/** "25 Dec" */
export function shortDay(time: string): string {
  return SHORT_DAY.format(new Date(time));
}

/** "14:05", or with the seconds "14:05:09" */
export function clock(time: string, isExact = false): string {
  return (isExact ? EXACT_CLOCK : CLOCK).format(new Date(time));
}

const STEPS = [
  { until: 60, unit: "s", seconds: 1 },
  { until: 3600, unit: "min", seconds: 60 },
  { until: 86_400, unit: "h", seconds: 3600 },
  { until: 30 * 86_400, unit: "days", seconds: 86_400 },
];

/** "3 min ago". What is older than a month gets its day. */
export function ago(time: string, now = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - Date.parse(time)) / 1000));
  const step = STEPS.find(({ until }) => seconds < until);
  if (!step) return day(time);
  const number = Math.floor(seconds / step.seconds);
  return `${number} ${number === 1 ? step.unit.replace("days", "day") : step.unit} ago`;
}
