import { useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { useCalls, type Call } from "../api/callHooks";
import { LevelMark } from "../components/calls/Level";
import { Row, RowsHead, RowsLoading } from "../components/calls/Rows";
import { useT } from "../i18n";
import { formatPhone } from "../lib/format";
import { calledText } from "../lib/when";
import { useSettings } from "../stores/settingsStore";

/** Every phone call the AI answered, one row each. A new call appears on top by itself. */
export default function CallsPage() {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const [size, setSize] = useState(100);
  const list = useCalls(size);
  const [params] = useSearchParams();
  const old = params.get("id"); // the old address of a call: /calls?id=5
  if (old && /^\d+$/.test(old)) return <Navigate to={`/calls/${old}`} replace />;
  const items = list.data?.items ?? [];

  const reason = (c: Call) => {
    if (c.status === "live") return <span className="tag tag-red">● {t("calls.live")}</span>;
    if (c.status === "pending") return <span className="font-normal text-muted">{t("calls.pending")}</span>;
    if (c.note?.empty) return <span className="text-muted">{t("calls.nothingSaid")}</span>;
    return c.facts.wants.value || "—";
  };

  return (
    <div className="scroll-thin flex min-h-0 flex-1 flex-col overflow-y-auto">
      <h1 className="shrink-0 px-4 py-5 text-xl sm:px-6">{t("nav.calls")}</h1>
      {list.isLoading ? (
        <RowsLoading />
      ) : !items.length ? (
        <p className="border-t border-line px-6 py-16 text-center text-muted">{t("calls.empty")}</p>
      ) : (
        <div className="border-t border-line">
          <RowsHead cols={[t("fact.name"), t("calls.called"), t("fact.wants"), t("fact.number"), t("fact.check")]} />
          {items.map((c) => (
            <Row
              key={c.id}
              to={`/calls/${c.id}`}
              state={{ from: "/calls" }}
              bold={!c.is_read}
              cells={[
                <span className="flex min-w-0 items-center gap-2">
                  {!c.is_read && <span className="tag tag-inv">{t("calls.new")}</span>}
                  <span className="truncate font-semibold">{c.facts.name.value || formatPhone(c.facts.number.value) || t("calls.unknownCaller")}</span>
                </span>,
                <span className="tabular">{calledText(c, lang)}</span>,
                reason(c),
                <span className="tabular">{formatPhone(c.facts.number.value) || "—"}</span>,
                c.note?.empty ? null : <LevelMark level={c.level} short />,
              ]}
            />
          ))}
          {(list.data?.total ?? 0) > items.length && size < 1000 && (
            <div className="p-4 text-center">
              <button className="btn" onClick={() => setSize((n) => Math.min(1000, n + 200))}>
                {t("lib.loadMore")}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
