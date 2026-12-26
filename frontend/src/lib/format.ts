export function formatTime(ms: number | null | undefined, withMs = false): string {
  if (ms == null || !isFinite(ms)) return "--:--";
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const base = h > 0 ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return withMs ? `${base}.${String(Math.floor(ms % 1000)).padStart(3, "0")}` : base;
}

// written out here: browsers often have no Georgian dates and would show English ones
const KA_DAYS = ["კვირა", "ორშაბათი", "სამშაბათი", "ოთხშაბათი", "ხუთშაბათი", "პარასკევი", "შაბათი"];
const KA_MONTHS = ["იანვარი", "თებერვალი", "მარტი", "აპრილი", "მაისი", "ივნისი", "ივლისი", "აგვისტო", "სექტემბერი", "ოქტომბერი", "ნოემბერი", "დეკემბერი"];

/** 24-hour clock: "14:05". */
export const clockText = (d: Date) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;

/** "Mon, 28 Dec" or "Monday, 28 December"; without the weekday "28 Dec". */
export function dateText(d: Date, lang: string, style: "short" | "long", weekday = true): string {
  if (lang !== "ka") return d.toLocaleDateString("en-GB", { weekday: weekday ? style : undefined, day: "numeric", month: style });
  const cut = (w: string) => (style === "long" ? w : w.slice(0, 3));
  return `${weekday ? `${cut(KA_DAYS[d.getDay()])}, ` : ""}${d.getDate()} ${cut(KA_MONTHS[d.getMonth()])}`;
}

export function formatDate(iso: string | null | undefined, lang: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (lang === "ka") return `${dateText(d, lang, "short", false)} ${d.getFullYear()}, ${clockText(d)}`;
  try {
    return d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch {
    return d.toLocaleString();
  }
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** A Georgian phone number in groups: "599313710" -> "599 31 37 10", "995599313710" -> "+995 599 31 37 10". */
export function formatPhone(raw: string | null | undefined): string {
  let d = (raw ?? "").replace(/\D/g, "");
  if (!d) return "";
  let prefix = "";
  if (d.startsWith("995") && d.length > 9) {
    prefix = "+995 ";
    d = d.slice(3);
  }
  // 5XX XX XX XX (mobile), 032 2XX XX XX (landline): 3 digits (twice for a landline), then pairs
  const head = d.startsWith("0") && d.length === 10 ? [d.slice(0, 3), d.slice(3, 6)] : [d.slice(0, 3)];
  const parts = head.filter(Boolean);
  for (let i = parts.join("").length; i < d.length; i += 2) parts.push(d.slice(i, i + 2));
  return prefix + parts.join(" ");
}
