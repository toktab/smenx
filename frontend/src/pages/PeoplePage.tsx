import clsx from "clsx";
import { ArrowUpDown, Check, ListFilter, Search } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { usePeople, type Person } from "../api/callHooks";
import { LevelMark } from "../components/calls/Level";
import { Row, RowsHead, RowsLoading } from "../components/calls/Rows";
import { Popover } from "../components/ui/Popover";
import { useT, type TKey } from "../i18n";
import { formatPhone } from "../lib/format";
import { isoDay, isPast, visitText } from "../lib/when";
import { useSettings } from "../stores/settingsStore";

const SORTS = ["soon", "newest", "name"] as const;
const FILTERS = ["all", "today", "week", "noDay", "past", "check"] as const;
type Sort = (typeof SORTS)[number];
type Filter = (typeof FILTERS)[number];

const newest = (a: Person, b: Person) => b.calls[0] - a.calls[0];

/** Who comes next is first; then people without a day; then visits that have passed, the latest first. */
function soonest(now: number) {
  const at = (p: Person) => `${p.facts.day.value} ${p.facts.time.value || "99"}`;
  const group = (p: Person) => (!p.facts.day.value ? 1 : isPast(p.facts, now) ? 2 : 0);
  return (a: Person, b: Person) => {
    const g = group(a);
    if (g !== group(b)) return g - group(b);
    return g === 1 ? newest(a, b) : g === 0 ? at(a).localeCompare(at(b)) : at(b).localeCompare(at(a));
  };
}

function matches(p: Person, q: string): boolean {
  const text = q.trim().toLowerCase();
  if (!text) return true;
  const digits = /^[\d\s+()-]+$/.test(text) ? text.replace(/\D/g, "") : "";
  if (digits && p.facts.number.value.includes(digits)) return true;
  return `${p.facts.name.value} ${p.facts.wants.value} ${p.facts.when_text}`.toLowerCase().includes(text);
}

function Pick<T extends string>({ icon, label, options, value, onPick, name, marked }: { icon: ReactNode; label: string; options: readonly T[]; value: T; onPick: (v: T) => void; name: (v: T) => string; marked?: boolean }) {
  return (
    <Popover
      label={label}
      trigger={() => (
        <button type="button" className={clsx("btn h-10", marked && "border-[var(--text)]")}>
          {icon}
          <span className={clsx(!marked && "hidden sm:inline")}>{marked ? name(value) : label}</span>
        </button>
      )}
    >
      {(close) =>
        options.map((o) => (
          <button
            key={o}
            type="button"
            role="menuitemradio"
            aria-checked={o === value}
            className="menu-item whitespace-nowrap"
            onClick={() => {
              onPick(o);
              close();
            }}
          >
            <Check size={15} className={clsx(o !== value && "invisible")} /> {name(o)}
          </button>
        ))
      }
    </Popover>
  );
}

/** Everybody who called, one row each. Who comes soon is on top. */
export default function PeoplePage() {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const list = usePeople();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>("soon");
  const [filter, setFilter] = useState<Filter>("all");
  const [shown, setShown] = useState(100);
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 60_000); // visits pass while the page is open
    return () => clearInterval(id);
  }, []);
  const today = isoDay();
  const all = list.data?.items;

  const items = useMemo(() => {
    const week = isoDay(7);
    const keep = (p: Person) => {
      const day = p.facts.day.value;
      if (filter === "today") return day === today;
      if (filter === "week") return !!day && !isPast(p.facts, now) && day <= week;
      if (filter === "noDay") return !day;
      if (filter === "past") return isPast(p.facts, now);
      if (filter === "check") return p.level === "yellow" || p.level === "red";
      return true;
    };
    const order =
      sort === "soon" ? soonest(now) : sort === "newest" ? newest : (a: Person, b: Person) => (a.facts.name.value || "\uffff").localeCompare(b.facts.name.value || "\uffff", "ka");
    return (all ?? []).filter((p) => keep(p) && matches(p, q)).sort(order);
  }, [all, filter, sort, q, today, now]);

  return (
    <div className="scroll-thin flex min-h-0 flex-1 flex-col overflow-y-auto">
      <div className="flex shrink-0 items-center gap-2 px-4 py-4 sm:px-6">
        <h1 className="mr-auto hidden text-xl md:block">{t("nav.people")}</h1>
        <label className="relative min-w-0 flex-1 md:max-w-sm">
          <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input type="search" className="input h-10 w-full" style={{ paddingLeft: 36 }} placeholder={t("people.search")} aria-label={t("people.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <Pick icon={<ArrowUpDown size={16} />} label={t("people.sort")} options={SORTS} value={sort} onPick={setSort} name={(v) => t(`people.sort.${v}` as TKey)} />
        <Pick icon={<ListFilter size={16} />} label={t("people.filter")} options={FILTERS} value={filter} onPick={setFilter} name={(v) => t(`people.filter.${v}` as TKey)} marked={filter !== "all"} />
      </div>
      {list.isLoading ? (
        <RowsLoading />
      ) : !items.length ? (
        <p className="border-t border-line px-6 py-16 text-center text-muted">{all?.length ? t("lib.noResults") : t("people.empty")}</p>
      ) : (
        <div className="border-t border-line">
          <RowsHead cols={[t("fact.name"), t("fact.when"), t("fact.wants"), t("fact.number"), t("fact.check")]} />
          {items.slice(0, shown).map((p) => (
            <Row
              key={p.calls[p.calls.length - 1]}
              to={`/calls/${p.call_id}`}
              state={{ from: "/" }}
              dim={isPast(p.facts, now)}
              cells={[
                <span className="font-semibold">{p.facts.name.value || formatPhone(p.facts.number.value)}</span>,
                <span className={clsx("tabular", p.facts.day.value === today && "font-semibold")}>{visitText(p.facts, lang) || "—"}</span>,
                p.facts.wants.value || "—",
                <span className="tabular">{formatPhone(p.facts.number.value) || "—"}</span>,
                <LevelMark level={p.level} short />,
              ]}
            />
          ))}
          {items.length > shown && (
            <div className="p-4 text-center">
              <button className="btn" onClick={() => setShown((n) => n + 100)}>
                {t("lib.loadMore")}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
