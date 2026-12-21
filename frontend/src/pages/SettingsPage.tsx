import { useQueryClient } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { useHealth, useServerSettings } from "../api/hooks";
import { useAnswererSettings } from "../components/settings/AnswererSettings";
import { BackupSection } from "../components/settings/BackupSection";
import { NoiseFilterControl } from "../components/settings/NoiseFilter";
import { AiPicker, SttPicker } from "../components/settings/ModelPicker";
import { ShortcutsList } from "../components/settings/Shortcuts";
import { Usage } from "../components/settings/Usage";
import { useT } from "../i18n";
import { useSettings } from "../stores/settingsStore";

function Section({ id, title, extra, children, pad = true }: { id: string; title?: string; extra?: ReactNode; children: ReactNode; pad?: boolean }) {
  return (
    <section id={id} className="panel scroll-mt-4">
      {title && (
        <div className="panel-head">
          <h2>{title}</h2>
          {extra}
        </div>
      )}
      <div className={pad ? "px-[18px] py-4" : undefined}>{children}</div>
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex min-h-12 items-center justify-between gap-4 border-b border-[var(--row-line)] text-sm last:border-b-0">
      <span>{label}</span>
      {children}
    </label>
  );
}

function Toggle<T extends string>({ value, options, onChange, label }: { value: T; options: { v: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <span className="flex overflow-hidden rounded-md border border-[var(--border-strong)]" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.v}
          type="button"
          aria-pressed={value === o.v}
          className={`h-[30px] px-3 text-[13px] font-semibold ${value === o.v ? "bg-[var(--text)] text-[var(--bg)]" : "bg-surface text-fg hover:bg-surface-2"}`}
          onClick={() => onChange(o.v)}
        >
          {o.label}
        </button>
      ))}
    </span>
  );
}

function HealthRow({ label, ok, value }: { label: string; ok: boolean; value: string }) {
  return (
    <div className="flex h-[38px] items-center justify-between gap-3 border-b border-[var(--row-line)] text-[13px] last:border-b-0">
      <span className="text-[var(--text-2)]">{label}</span>
      <span className={`tag ${ok ? "tag-green" : "tag-red"}`}>● {value}</span>
    </div>
  );
}

/**
 * Everything you can set or check, on one full-width page: a section menu on the left and the
 * sections in columns: phone answerer and AI models, look & feel, usage and status, backup, shortcuts, privacy.
 */
export default function SettingsPage() {
  const t = useT();
  const s = useSettings();
  const server = useServerSettings();
  const health = useHealth();
  const qc = useQueryClient();
  const stats = server.data?._stats;
  useEffect(() => {
    void qc.invalidateQueries({ queryKey: ["settings"] });
  }, [qc]);
  const h = health.data;
  const sections = [
    { id: "answerer", label: t("ans.settings") },
    { id: "models", label: t("settings.models") },
    { id: "general", label: t("settings.general") },
    { id: "usage", label: t("usage.title") },
    { id: "health", label: t("settings.health") },
    { id: "backup", label: t("backup.title") },
    { id: "shortcuts", label: t("shortcuts.title") },
    { id: "privacy", label: t("settings.privacy") },
  ];

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:overflow-hidden">
      <div className="pagebar shrink-0 items-center px-4 py-3.5 sm:px-6">
        <div>
          <h1 className="text-xl">{t("settings.title")}</h1>
          <div className="mt-0.5 text-xs text-muted">{t("settings.autosave")}</div>
        </div>
      </div>
      <div className="flex-1 lg:flex lg:min-h-0">
        <nav className="hidden w-[232px] shrink-0 flex-col gap-0.5 border-r border-line px-3 py-4 lg:flex" aria-label={t("settings.title")}>
          {sections.map((x) => (
            <a
              key={x.id}
              href={`#${x.id}`}
              className="flex h-9 items-center rounded-md px-3 text-sm font-medium text-fg hover:bg-[var(--surface-3)]"
              onClick={(e) => {
                e.preventDefault();
                document.getElementById(x.id)?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
            >
              {x.label}
            </a>
          ))}
        </nav>
        <div className="scroll-thin flex-1 px-4 pb-10 pt-5 sm:px-6 lg:min-h-0 lg:overflow-y-auto">
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)]">
            <div className="flex min-w-0 flex-col gap-5">
              <Section id="answerer" title={t("ans.settings")}>
                <div className="flex flex-wrap items-center gap-4">
                  <p className="min-w-48 flex-1 text-sm leading-relaxed text-muted">{t("ans.settingsHint")}</p>
                  <button className="btn btn-primary" onClick={() => useAnswererSettings.getState().set(true)}>
                    <Bot size={16} /> {t("settings.edit")}
                  </button>
                </div>
                <div className="mt-4 border-t border-[var(--row-line)] pt-4">
                  <NoiseFilterControl />
                </div>
              </Section>
              <Section id="models" title={t("settings.models")}>
                <div className="flex flex-col gap-3">
                  <SttPicker />
                  <AiPicker />
                </div>
              </Section>
            </div>

            <div className="flex min-w-0 flex-col gap-5">
              <Section id="general" title={t("settings.general")}>
                <div className="-my-2">
                  <Row label={t("nav.language")}>
                    <Toggle label={t("nav.language")} value={s.language} onChange={(v) => s.set({ language: v })} options={[{ v: "ka", label: "ქართ." }, { v: "en", label: "Eng" }]} />
                  </Row>
                  <Row label={t("settings.theme")}>
                    <Toggle
                      label={t("settings.theme")}
                      value={s.theme}
                      onChange={(v) => s.set({ theme: v })}
                      options={[
                        { v: "light", label: t("settings.light") },
                        { v: "dark", label: t("settings.dark") },
                      ]}
                    />
                  </Row>
                  <Row label={t("tr.fontSize")}>
                    <span className="flex items-center gap-2">
                      <input type="range" min={16} max={28} value={s.font_size} onChange={(e) => s.set({ font_size: +e.target.value })} className="w-28 accent-[var(--text)]" />
                      <span className="tabular w-6 text-right">{s.font_size}</span>
                    </span>
                  </Row>
                  <Row label={t("settings.pauseEditing")}>
                    <input type="checkbox" className="h-[18px] w-[18px] accent-[var(--text)]" checked={s.pause_while_editing} onChange={(e) => s.set({ pause_while_editing: e.target.checked })} />
                  </Row>
                </div>
              </Section>
              <Section id="usage">
                <Usage />
              </Section>
              <Section id="health" title={t("settings.health")}>
                <div className="-my-2">
                  <HealthRow label="MySQL" ok={h?.db === "ok"} value={h?.db ?? "?"} />
                  <HealthRow label="ElevenLabs API key" ok={h?.elevenlabs_key === "set"} value={h?.elevenlabs_key ?? "?"} />
                  <HealthRow label="ffmpeg" ok={!!h?.ffprobe && h.ffprobe !== "missing"} value={String(h?.ffprobe ?? "?")} />
                  <div className="flex h-[38px] items-center justify-between border-b border-[var(--row-line)] text-[13px]">
                    <span className="text-[var(--text-2)]">{t("settings.model")}</span>
                    <span>{h?.model ?? "—"}</span>
                  </div>
                  <div className="flex h-[38px] items-center justify-between border-b border-[var(--row-line)] text-[13px]">
                    <span className="text-[var(--text-2)]">{t("settings.cost")}</span>
                    <span className="tabular">${(stats?.total_cost_usd ?? 0).toFixed(4)}</span>
                  </div>
                  <div className="flex h-[38px] items-center justify-between text-[13px]">
                    <span className="text-[var(--text-2)]">{t("settings.audioHours")}</span>
                    <span className="tabular">{(stats?.total_audio_hours ?? 0).toFixed(2)} h</span>
                  </div>
                </div>
              </Section>
            </div>

            <div className="flex min-w-0 flex-col gap-5">
              <Section id="backup">
                <div className="text-sm">
                  <BackupSection />
                </div>
              </Section>
              <Section id="shortcuts" title={t("shortcuts.title")}>
                <ShortcutsList />
              </Section>
              <Section id="privacy" title={t("settings.privacy")}>
                <p className="text-[13px] leading-relaxed text-[var(--text-2)]">{t("settings.privacyBody")}</p>
              </Section>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
