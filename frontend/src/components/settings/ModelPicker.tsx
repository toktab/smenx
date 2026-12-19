import { useQueryClient } from "@tanstack/react-query";
import { AudioLines, RefreshCw, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import type { CheckResult, ModelInfo } from "../../api/client";
import { useAiCheck, useAiModels, useSttCheck, useSttModels } from "../../api/aiHooks";
import { useT } from "../../i18n";
import { useSettings } from "../../stores/settingsStore";

function StatusDot({ loading, result, error }: { loading: boolean; result?: CheckResult; error?: unknown }) {
  const t = useT();
  const state = loading ? "checking" : result?.ok ? "online" : "offline";
  const color = state === "checking" ? "var(--text-muted)" : state === "online" ? "var(--success)" : "var(--danger)";
  const label =
    state === "checking"
      ? t("models.checking")
      : state === "online"
        ? `${t("models.online")}${result?.latency_ms ? ` · ${result.latency_ms} ms` : ""}`
        : result?.message || (error as Error)?.message || t("models.offline");
  return (
    <span className="flex min-w-0 items-center gap-1.5 text-xs" style={{ color }} title={label} role="status" aria-live="polite">
      <span className={`h-2 w-2 shrink-0 rounded-full ${state === "checking" ? "animate-pulse" : ""}`} style={{ background: color }} />
      <span className="truncate">{label}</span>
    </span>
  );
}

function Picker({
  icon,
  label,
  value,
  options,
  onChange,
  status,
  onRecheck,
  extra,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  options: { value: string; label: string; group?: string }[];
  onChange: (v: string) => void;
  status: ReactNode;
  extra?: ReactNode;
  onRecheck: () => void;
}) {
  const t = useT();
  return (
    <div className="card flex min-w-0 flex-1 items-center gap-3 px-4 py-3">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">{icon}</div>
      <div className="min-w-0 flex-1">
        <div className="mb-1 text-xs text-muted">{label}</div>
        <select className="input h-8 w-full px-2 text-sm" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label}>
          {options.filter((o) => !o.group).map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
          {[...new Set(options.filter((o) => o.group).map((o) => o.group!))].map((g) => (
            <optgroup key={g} label={g}>
              {options.filter((o) => o.group === g).map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        <div className="mt-1.5">{status}</div>
        {extra}
      </div>
      <button className="btn btn-ghost btn-icon h-8 w-8 shrink-0" onClick={onRecheck} title={t("models.recheck")} aria-label={t("models.recheck")}>
        <RefreshCw size={14} />
      </button>
    </div>
  );
}

export function SttPicker() {
  const t = useT();
  const qc = useQueryClient();
  const { stt_model, set } = useSettings();
  const list = useSttModels();
  const value = stt_model && list.data?.models.some((m) => m.id === stt_model) ? stt_model : (list.data?.default ?? "scribe_v3");
  const check = useSttCheck(list.data ? value : null);
  return (
    <Picker
      icon={<AudioLines size={18} />}
      label={t("models.stt")}
      value={value}
      options={(list.data?.models ?? [{ id: value, name: value }]).map((m) => ({ value: m.id, label: m.name }))}
      onChange={(v) => set({ stt_model: v })}
      status={<StatusDot loading={check.isFetching || list.isLoading} result={check.data} error={check.error} />}
      onRecheck={() => qc.invalidateQueries({ queryKey: ["stt-check"] })}
    />
  );
}

export function AiPicker() {
  const t = useT();
  const qc = useQueryClient();
  const { ai_model, set } = useSettings();
  const list = useAiModels();
  const models: ModelInfo[] = list.data?.models ?? [];
  const value = ai_model && models.some((m) => m.id === ai_model) ? ai_model : "";
  const effective = value || list.data?.default || null;
  const check = useAiCheck(list.data?.ok ? effective : null);
  const providers = list.data?.providers ?? [];
  const pname = (id?: string) => providers.find((p) => p.id === id)?.name ?? id ?? "";
  const options = [
    { value: "", label: `${t("models.auto")}${list.data?.default ? ` — ${list.data.default}` : ""}` },
    ...models.map((m) => {
      const bare = m.id.includes(":") ? m.id.split(":").slice(1).join(":") : m.id;
      return { value: m.id, label: m.name === bare ? bare : `${m.name} (${bare})`, group: pname(m.provider) };
    }),
  ];
  const result = list.data && !list.data.ok ? list.data : check.data;
  return (
    <Picker
      icon={<Sparkles size={18} />}
      label={t("models.ai")}
      value={value}
      options={options}
      onChange={(v) => set({ ai_model: v || null })}
      status={<StatusDot loading={list.isFetching || check.isFetching} result={result} error={list.error ?? check.error} />}
      onRecheck={() => {
        qc.invalidateQueries({ queryKey: ["ai-models"] });
        qc.invalidateQueries({ queryKey: ["ai-check"] });
      }}
      extra={
        providers.length > 0 && (
          <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted">
            {providers.map((p) => (
              <span key={p.id} className="flex items-center gap-1" title={p.message}>
                <span
                  className="h-1.5 w-1.5 rounded-full"
                  style={{ background: p.ok ? "var(--success)" : p.status === "no_api_key" ? "var(--text-muted)" : "var(--danger)" }}
                />
                {p.name}
                {!p.ok && p.status === "no_api_key" ? ` · ${t("models.noKey")}` : ""}
              </span>
            ))}
          </div>
        )
      }
    />
  );
}

export function ModelPickers() {
  return (
    <div className="mx-auto mb-5 flex max-w-3xl flex-col gap-3 sm:flex-row">
      <SttPicker />
      <AiPicker />
    </div>
  );
}
