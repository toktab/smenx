import type { Call, CallFacts } from "../api/callHooks";
import { translate } from "../i18n";
import type { Lang } from "../stores/settingsStore";
import { clockText, dateText } from "./format";

/** When the call was. The server keeps started_at in UTC without saying so; created_at is local time. */
export function callStart(c: { started_at: string | null; created_at?: string | null }): string | null {
  if (!c.started_at) return c.created_at ?? null;
  return /Z|[+-]\d\d:\d\d$/.test(c.started_at) ? c.started_at : `${c.started_at}Z`;
}

/** A date as the backend writes it: 2026-12-28 (in the viewer's time zone), `plus` days later. */
export function isoDay(plus = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + plus);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** "Today", "Tomorrow", else "Mon, 28 Dec" (long: "Monday, 28 December"). */
export function dayText(day: string, lang: Lang, long = false): string {
  if (!day) return "";
  const [y, m, d] = day.split("-").map(Number);
  const text = dateText(new Date(y, m - 1, d), lang, long ? "long" : "short");
  const near = day === isoDay() ? translate(lang, "when.today") : day === isoDay(1) ? translate(lang, "when.tomorrow") : "";
  return near ? (long ? `${near}, ${text}` : near) : text;
}

/** The visit in one line: "Mon, 28 Dec 13:00". Without a day, the caller's own words. */
export function visitText(f: CallFacts, lang: Lang): string {
  return f.day.value ? `${dayText(f.day.value, lang)} ${f.time.value}`.trim() : f.when_text;
}

const LATE_MS = 60 * 60_000;

/** The visit is over: its hour passed more than an hour ago (without an hour: its day passed). */
export function isPast(f: CallFacts, now: number): boolean {
  if (!f.day.value) return false;
  const [y, m, d] = f.day.value.split("-").map(Number);
  const [h, min] = f.time.value ? f.time.value.split(":").map(Number) : [24, 0];
  return new Date(y, m - 1, d, h, min).getTime() + (f.time.value ? LATE_MS : 0) < now;
}

/** When the call came in: "14:45" today, else "21 Dec 17:24". */
export function calledText(c: Pick<Call, "started_at" | "created_at">, lang: Lang): string {
  const iso = callStart(c);
  if (!iso) return "";
  const d = new Date(iso);
  if (d.toDateString() === new Date().toDateString()) return `${translate(lang, "when.today")} ${clockText(d)}`;
  return `${dateText(d, lang, "short", false)} ${clockText(d)}`;
}
