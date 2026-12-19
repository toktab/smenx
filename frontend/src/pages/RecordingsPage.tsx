import { Mic, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useRecordings } from "../api/hooks";
import { Recorder } from "../components/recordings/Recorder";
import { RecordingRow } from "../components/recordings/RecordingRow";
import { UploadDropzone } from "../components/recordings/UploadDropzone";
import { useT } from "../i18n";

const STATUSES = ["", "ready", "transcribing", "failed"] as const;

/**
 * The start page, full width: the list of all recordings (status tabs and search) on the left,
 * and "New" on the right: record with the microphone (the recorder opens right there) or upload a file.
 */
export default function RecordingsPage() {
  const t = useT();
  const [recording, setRecording] = useState(false);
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
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:overflow-hidden">
      <div className="pagebar shrink-0">
        <div className="min-w-[220px] flex-1 px-4 py-3.5 sm:px-6">
          <h1 className="text-xl">{t("nav.library")}</h1>
          <div className="mt-0.5 text-xs text-muted">{t("home.pageSub")}</div>
        </div>
        {list.data && (
          <div className="kpi max-w-[200px] border-l border-line">
            <div className="lbl">{t("lib.title")}</div>
            <div className="kpi-value mt-1">{list.data.total}</div>
          </div>
        )}
        <div className="flex items-center gap-2 px-4 py-2 sm:px-6">
          <button type="button" className="btn btn-primary" onClick={() => setRecording(true)}>
            <span className="h-2 w-2 rounded-full bg-[#ef4444]" /> {t("home.record")}
          </button>
        </div>
      </div>

      <div className="flex-1 lg:grid lg:min-h-0 lg:grid-cols-[minmax(0,1fr)_380px]">
        {/* All recordings */}
        <section className="flex flex-col lg:min-h-0" aria-label={t("lib.title")}>
          <div className="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-4 sm:px-6">
            {STATUSES.map((st) => (
              <button key={st || "all"} type="button" className={`tab ${status === st ? "on" : ""}`} onClick={() => setStatus(st)}>
                {st ? t(`status.${st}` as const) : t("lib.all")}
              </button>
            ))}
            <label className="relative my-2 ml-auto w-full sm:w-72">
              <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted" />
              <input className="input h-8 w-full text-[13px]" style={{ paddingLeft: 32 }} placeholder={t("lib.search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("lib.search")} />
            </label>
          </div>
          <div className="scroll-thin lg:flex-1 lg:overflow-y-auto">
            {list.isLoading ? (
              <div className="space-y-3 p-6">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="shimmer h-14" />
                ))}
              </div>
            ) : items.length ? (
              <div>
                {items.map((r) => (
                  <RecordingRow key={r.id} rec={r} />
                ))}
              </div>
            ) : (
              <p className="py-12 text-center text-muted">{search || status ? t("lib.noResults") : t("home.empty")}</p>
            )}
            {list.data && items.length < list.data.total && (
              <div className="flex items-center gap-3 border-t border-line px-4 py-3 text-[13px] text-muted sm:px-6">
                <span className="tabular">
                  {items.length} / {list.data.total}
                </span>
                <button className="btn ml-auto h-8" onClick={() => setPages((p) => p + 1)}>
                  {t("lib.loadMore")}
                </button>
              </div>
            )}
          </div>
        </section>

        {/* New: record or upload */}
        <aside className="scroll-thin flex flex-col gap-4 border-t border-line bg-surface-2 p-4 sm:p-5 lg:min-h-0 lg:overflow-y-auto lg:border-l lg:border-t-0" aria-label={t("home.record")}>
          <div className="lbl">{t("home.title")}</div>
          <p className="-mt-2 text-xs leading-relaxed text-muted">{t("home.subtitle")}</p>
          {recording ? (
            <div className="panel relative px-4 py-8">
              <button className="btn btn-ghost btn-icon absolute right-2 top-2" onClick={() => setRecording(false)} aria-label={t("common.close")}>
                <X size={16} />
              </button>
              <Recorder onClose={() => setRecording(false)} />
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setRecording(true)}
              className="panel flex w-full flex-col items-center justify-center gap-2.5 p-5 text-center transition-colors hover:border-[var(--text-muted)]"
            >
              <div className="flex h-16 w-16 items-center justify-center rounded-full text-white" style={{ background: "var(--record)" }}>
                <Mic size={26} />
              </div>
              <div className="text-[15px] font-semibold">{t("home.record")}</div>
              <div className="text-xs text-muted">{t("home.recordHint")}</div>
            </button>
          )}
          <UploadDropzone />
        </aside>
      </div>
    </div>
  );
}
