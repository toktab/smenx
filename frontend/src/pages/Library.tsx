import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useRecordings } from "../api/hooks";
import { RecordingRow } from "../components/RecordingRow";
import { useT } from "../i18n";

const STATUSES = ["", "ready", "transcribing", "failed"] as const;

export default function Library() {
  const t = useT();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>("");
  const [pages, setPages] = useState(1);
  useEffect(() => {
    const id = setTimeout(() => {
      setSearch(q);
      setPages(1);
    }, 300);
    return () => clearTimeout(id);
  }, [q]);
  const list = useRecordings({ search, status, page: 1, page_size: 20 * pages });
  const items = list.data?.items ?? [];
  return (
    <div className="scroll-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-4xl px-4 pb-24 pt-10 sm:px-6">
        <h1 className="mb-6 text-3xl">{t("lib.title")}</h1>
        <div className="mb-6 flex flex-col gap-3 sm:flex-row">
          <label className="relative flex-1">
            <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
            <input className="input w-full pl-9" placeholder={t("lib.search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("lib.search")} />
          </label>
          <div className="flex gap-1 rounded-[10px] border border-line bg-surface p-1">
            {STATUSES.map((s) => (
              <button key={s || "all"} className={`btn h-8 border-0 ${status === s ? "bg-accent-soft text-accent" : "btn-ghost"}`} onClick={() => setStatus(s)}>
                {s ? t(`status.${s}` as const) : t("lib.all")}
              </button>
            ))}
          </div>
        </div>
        {list.isLoading ? (
          <div className="space-y-3">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="shimmer h-16" />
            ))}
          </div>
        ) : items.length ? (
          <div className="space-y-1">
            {items.map((r) => (
              <RecordingRow key={r.id} rec={r} />
            ))}
          </div>
        ) : (
          <p className="py-16 text-center text-muted">{search || status ? t("lib.noResults") : t("lib.empty")}</p>
        )}
        {list.data && items.length < list.data.total && (
          <div className="mt-6 text-center">
            <button className="btn" onClick={() => setPages((p) => p + 1)}>
              {t("lib.loadMore")}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
