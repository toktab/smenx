export function formatTime(ms: number | null | undefined, withMs = false): string {
  if (ms == null || !isFinite(ms)) return "--:--";
  const total = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const base = h > 0 ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return withMs ? `${base}.${String(Math.floor(ms % 1000)).padStart(3, "0")}` : base;
}

export function formatDate(iso: string | null | undefined, lang: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  try {
    return d.toLocaleString(lang === "ka" ? "ka-GE" : "en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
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
