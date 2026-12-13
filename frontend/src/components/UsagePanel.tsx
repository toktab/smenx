import { useQuery } from "@tanstack/react-query";
import { Gauge, Loader2, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { useSttModels } from "../api/aiHooks";
import { useT } from "../i18n";
import { formatDate } from "../lib/format";
import { useSettings } from "../stores/settingsStore";
import { Popover } from "./Popover";

interface Usage {
  ok: boolean;
  message?: string;
  model: string;
  tier: string;
  status: string;
  credits_used: number;
  credits_limit: number;
  credits_left: number;
  reset_at: string | null;
  credits_per_minute: number;
  rate_source: "measured" | "default";
  rate_samples: number;
  minutes_left: number | null;
}

const fmtMin = (m: number) => (m >= 90 ? `${Math.floor(m / 60)} h ${Math.round(m % 60)} min` : `${Math.round(m)} min`);

function UsageBody() {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const sttModel = useSettings((s) => s.stt_model);
  const models = useSttModels();
  const model = sttModel ?? models.data?.default ?? "scribe_v3";
  const q = useQuery({
    queryKey: ["stt-usage", model],
    queryFn: () => api<Usage>(`/stt/usage?model=${encodeURIComponent(model)}`),
    staleTime: 30_000,
    retry: 0,
  });
  const u = q.data;
  const name = models.data?.models.find((m) => m.id === model)?.name ?? model;
  const pct = u?.ok && u.credits_limit ? Math.min(100, (u.credits_used / u.credits_limit) * 100) : 0;
  const barColor = pct > 90 ? "var(--danger)" : pct > 70 ? "var(--warning)" : "var(--success)";
  return (
    <div className="space-y-4 text-sm">
      <div className="flex items-center gap-2">
        <h3 className="text-base">{t("usage.title")}</h3>
        <button className="btn btn-ghost btn-icon ml-auto h-8 w-8" onClick={() => q.refetch()} title={t("models.recheck")} aria-label={t("models.recheck")}>
          <RefreshCw size={14} className={q.isFetching ? "animate-spin" : ""} />
        </button>
      </div>
      <div className="text-xs text-muted">{name}</div>
      {q.isLoading ? (
        <div className="flex justify-center py-6 text-muted">
          <Loader2 size={18} className="animate-spin" />
        </div>
      ) : !u?.ok ? (
        <div className="rounded-[10px] bg-danger/10 p-3 text-danger">{u?.message ?? (q.error as Error)?.message ?? t("models.offline")}</div>
      ) : (
        <>
          <div className="flex items-center justify-between">
            <span className="text-muted">{t("usage.plan")}</span>
            <span className="rounded-full bg-accent-soft px-2.5 py-0.5 text-xs font-semibold capitalize text-accent">{u.tier}</span>
          </div>
          <div>
            <div className="mb-1.5 flex justify-between text-xs">
              <span className="text-muted">{t("usage.credits")}</span>
              <span className="tabular">
                {u.credits_used.toLocaleString()} / {u.credits_limit.toLocaleString()}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-surface-2">
              <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${pct}%`, background: barColor }} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-[10px] bg-surface-2 p-3">
              <div className="text-xs text-muted">{t("usage.left")}</div>
              <div className="tabular mt-0.5 text-lg font-semibold">{u.credits_left.toLocaleString()}</div>
            </div>
            <div className="rounded-[10px] bg-surface-2 p-3">
              <div className="text-xs text-muted">{t("usage.minutes")}</div>
              <div className="tabular mt-0.5 text-lg font-semibold">{u.minutes_left != null ? `≈ ${fmtMin(u.minutes_left)}` : "—"}</div>
            </div>
          </div>
          <div className="space-y-1 text-xs text-muted">
            {u.reset_at && (
              <div>
                {t("usage.resets")}: {formatDate(u.reset_at, lang)}
              </div>
            )}
            <div>
              ≈ {u.credits_per_minute} {t("usage.perMinute")} ·{" "}
              {u.rate_source === "measured" ? t("usage.measured").replace("{n}", String(u.rate_samples)) : t("usage.estimated")}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export function UsagePanel() {
  const t = useT();
  return (
    <Popover
      label={t("usage.title")}
      trigger={() => (
        <button className="btn btn-ghost btn-icon" aria-label={t("usage.title")} title={t("usage.title")}>
          <Gauge size={18} />
        </button>
      )}
      className="w-[340px] p-5"
    >
      {() => <UsageBody />}
    </Popover>
  );
}
