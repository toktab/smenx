import { useQueryClient } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { useHealth, useServerSettings } from "../api/hooks";
import { useAnswererSettings } from "../components/settings/AnswererSettings";
import { BackupSection } from "../components/settings/BackupSection";
import { AiPicker, SttPicker } from "../components/settings/ModelPicker";
import { ShortcutsList } from "../components/settings/Shortcuts";
import { Usage } from "../components/settings/Usage";
import { useT } from "../i18n";
import { useSettings } from "../stores/settingsStore";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="card p-5">
      <h2 className="mb-4 text-lg">{title}</h2>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex items-center justify-between gap-4 py-1.5 text-sm">
      <span>{label}</span>
      {children}
    </label>
  );
}

/**
 * Everything you can set or check, on one page, top to bottom:
 * look & feel, AI models, phone answerer, usage & status, backup, shortcuts, privacy.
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

  return (
    <div className="scroll-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-5 px-4 pb-24 pt-10 sm:px-6">
        <h1 className="text-3xl">{t("settings.title")}</h1>

        <Section title={t("settings.general")}>
          <Row label={t("nav.language")}>
            <select className="input h-8 px-2 text-sm" value={s.language} onChange={(e) => s.set({ language: e.target.value as typeof s.language })}>
              <option value="ka">ქართული</option>
              <option value="en">English</option>
            </select>
          </Row>
          <Row label={t("settings.theme")}>
            <select className="input h-8 px-2 text-sm" value={s.theme} onChange={(e) => s.set({ theme: e.target.value as typeof s.theme })}>
              <option value="light">{t("settings.light")}</option>
              <option value="dark">{t("settings.dark")}</option>
            </select>
          </Row>
          <Row label={t("tr.fontSize")}>
            <span className="flex items-center gap-2">
              <input type="range" min={16} max={28} value={s.font_size} onChange={(e) => s.set({ font_size: +e.target.value })} />
              <span className="tabular w-8 text-right text-muted">{s.font_size}</span>
            </span>
          </Row>
          <Row label={t("settings.pauseEditing")}>
            <input type="checkbox" checked={s.pause_while_editing} onChange={(e) => s.set({ pause_while_editing: e.target.checked })} />
          </Row>
        </Section>

        <Section title={t("settings.models")}>
          <div className="flex flex-col gap-3">
            <SttPicker />
            <AiPicker />
          </div>
        </Section>

        <Section title={t("ans.settings")}>
          <div className="flex items-center gap-4">
            <p className="flex-1 text-sm text-muted">{t("ans.settingsHint")}</p>
            <button className="btn" onClick={() => useAnswererSettings.getState().set(true)}>
              <Bot size={16} /> {t("settings.edit")}
            </button>
          </div>
        </Section>

        <section className="card p-5">
          <Usage />
        </section>

        <Section title={t("settings.health")}>
          <div className="space-y-1.5 text-sm">
            <div className="flex justify-between">
              <span className="text-muted">{t("settings.cost")}</span>
              <span className="tabular">${(stats?.total_cost_usd ?? 0).toFixed(4)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted">{t("settings.audioHours")}</span>
              <span className="tabular">{(stats?.total_audio_hours ?? 0).toFixed(2)} h</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted">{t("settings.model")}</span>
              <span>{health.data?.model ?? "—"}</span>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-muted">{t("settings.health")}</span>
              <span className="text-right">
                DB {health.data?.db ?? "?"} · API key {health.data?.elevenlabs_key ?? "?"} · ffmpeg {health.data?.ffprobe ?? "?"}
              </span>
            </div>
          </div>
        </Section>

        <section className="card p-5 text-sm">
          <BackupSection />
        </section>

        <Section title={t("shortcuts.title")}>
          <ShortcutsList />
        </Section>

        <Section title={t("settings.privacy")}>
          <p className="text-sm leading-relaxed text-muted">{t("settings.privacyBody")}</p>
        </Section>
      </div>
    </div>
  );
}
