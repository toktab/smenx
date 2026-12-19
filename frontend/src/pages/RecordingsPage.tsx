import { Mic, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useRecordings } from "../api/hooks";
import { Recorder } from "../components/recordings/Recorder";
import { RecordingRow } from "../components/recordings/RecordingRow";
import { UploadDropzone } from "../components/recordings/UploadDropzone";
import { useT } from "../i18n";

const STATUSES = ["", "ready", "transcribing", "failed"] as const;

/**
 * The start page. Two parts, top to bottom:
 *   1. "New": upload a file or record with the microphone (the recorder opens right here).
 *   2. The list of all recordings, with search and a status filter.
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
    <div className="scroll-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-4xl px-4 pb-24 pt-10 sm:px-6">
        {/* 1. New */}
        <section className="mb-12">
          <h1 className="mb-1 text-3xl">{t("home.title")}</h1>
          <p className="mb-6 text-muted">{t("home.subtitle")}</p>
          {recording ? (
            <div className="card relative px-4 py-10">
              <button className="btn btn-ghost btn-icon absolute right-3 top-3" onClick={() => setRecording(false)} aria-label={t("common.close")}>
                <X size={16} />
              </button>
              <Recorder onClose={() => setRecording(false)} />
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">
              <UploadDropzone />
              <button
                type="button"
                onClick={() => setRecording(true)}
                className="card flex min-h-[180px] w-full flex-col items-center justify-center gap-3 p-6 text-center transition-colors hover:border-[color-mix(in_srgb,var(--record)_40%,var(--border))]"
              >
                <div className="flex h-14 w-14 items-center justify-center rounded-full text-white" style={{ background: "var(--record)" }}>
                  <Mic size={26} />
                </div>
                <div>
                  <div className="text-lg font-semibold">{t("home.record")}</div>
                  <div className="mt-1 text-sm text-muted">{t("home.recordHint")}</div>
                </div>
              </button>
            </div>
          )}
        </section>

        {/* 2. All recordings */}
        <section>
          <h2 className="mb-4 text-xl">{t("lib.title")}</h2>
          <div className="mb-4 flex flex-col gap-3 sm:flex-row">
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
              {[0, 1, 2].map((i) => (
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
            <p className="py-12 text-center text-muted">{search || status ? t("lib.noResults") : t("home.empty")}</p>
          )}
          {list.data && items.length < list.data.total && (
            <div className="mt-6 text-center">
              <button className="btn" onClick={() => setPages((p) => p + 1)}>
                {t("lib.loadMore")}
              </button>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
