import { useQueryClient } from "@tanstack/react-query";
import { Languages, Library, Moon, Phone, Settings, Sun } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { api } from "../api/client";
import { useHealth, useServerSettings } from "../api/hooks";
import { useCalls } from "../api/callHooks";
import { useT } from "../i18n";
import { SERVER_KEYS, useSettings } from "../stores/settingsStore";
import { Popover } from "./Popover";
import { UsagePanel } from "./UsagePanel";
import { BackupSection } from "./BackupSection";
import { AnswererSettingsButton, AnswererSettingsModal } from "./AnswererSettings";
import { ShortcutsHelp } from "./ShortcutsHelp";
import { LiveRegion, Toasts } from "./Toasts";

function Logo() {
  return (
    <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="9" fill="var(--accent)" />
      <path d="M9 19v-6M13 22V10M17 20v-8M21 23V9M25 18v-4" stroke="white" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

/** Keep theme/lang/font in sync with <html> and with the server's app_settings table. */
function useSettingsSync() {
  const settings = useSettings();
  const server = useServerSettings();
  const loaded = useRef(false);

  useEffect(() => {
    document.documentElement.dataset.theme = settings.theme;
    document.documentElement.lang = settings.language;
    document.documentElement.style.setProperty("--transcript-size", `${settings.font_size}px`);
  }, [settings.theme, settings.language, settings.font_size]);

  useEffect(() => {
    if (!server.data || loaded.current) return;
    loaded.current = true;
    const patch: Record<string, unknown> = {};
    for (const k of SERVER_KEYS) if (server.data[k] !== undefined && server.data[k] !== null) patch[k] = server.data[k];
    settings.set(patch as any);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [server.data]);

  const snapshot = JSON.stringify(SERVER_KEYS.map((k) => settings[k]));
  useEffect(() => {
    if (!loaded.current) return;
    const id = setTimeout(() => {
      const body: Record<string, unknown> = {};
      for (const k of SERVER_KEYS) body[k] = useSettings.getState()[k];
      void api("/settings", { method: "PUT", json: body }).catch(() => {});
    }, 600);
    return () => clearTimeout(id);
  }, [snapshot]);
}

function SettingsPanel() {
  const t = useT();
  const s = useSettings();
  const server = useServerSettings();
  const health = useHealth();
  const qc = useQueryClient();
  const stats = server.data?._stats;
  return (
    <Popover
      label={t("nav.settings")}
      trigger={() => (
        <button
          className="btn btn-ghost btn-icon"
          aria-label={t("nav.settings")}
          title={t("nav.settings")}
          onClick={() => qc.invalidateQueries({ queryKey: ["settings"] })}
        >
          <Settings size={18} />
        </button>
      )}
      className="w-[360px] p-5"
    >
      {() => (
        <div className="space-y-4 text-sm">
          <h3 className="text-base">{t("settings.title")}</h3>
          <label className="flex items-center justify-between gap-3">
            <span>{t("settings.pauseEditing")}</span>
            <input type="checkbox" checked={s.pause_while_editing} onChange={(e) => s.set({ pause_while_editing: e.target.checked })} />
          </label>
          <label className="flex items-center justify-between gap-3">
            <span>{t("tr.fontSize")}</span>
            <span className="flex items-center gap-2">
              <input type="range" min={16} max={28} value={s.font_size} onChange={(e) => s.set({ font_size: +e.target.value })} />
              <span className="tabular w-8 text-right text-muted">{s.font_size}</span>
            </span>
          </label>
          <div className="space-y-1 rounded-[10px] bg-surface-2 p-3">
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
            <div className="flex justify-between">
              <span className="text-muted">{t("settings.health")}</span>
              <span>
                DB {health.data?.db ?? "?"} · API key {health.data?.elevenlabs_key ?? "?"} · ffmpeg {health.data?.ffprobe ?? "?"}
              </span>
            </div>
          </div>
          <BackupSection />
          <div>
            <h4 className="mb-1 font-semibold">{t("settings.privacy")}</h4>
            <p className="leading-relaxed text-muted">{t("settings.privacyBody")}</p>
          </div>
        </div>
      )}
    </Popover>
  );
}

function HealthBanner() {
  const t = useT();
  const health = useHealth();
  if (health.isError) return <div className="bg-danger/15 px-4 py-2 text-center text-sm text-danger">{t("common.backendDown")}</div>;
  const h = health.data;
  if (!h) return null;
  const msgs: string[] = [];
  if (h.db !== "ok") msgs.push(h.db === "no_tables" ? "Database tables missing — run: alembic upgrade head" : "Can't connect to MySQL — check DATABASE_URL in backend/.env");
  if (h.elevenlabs_key !== "set") msgs.push("ElevenLabs API key missing — add ELEVENLABS_API_KEY to backend/.env and restart the backend");
  if (!msgs.length) return null;
  return <div className="bg-warning/15 px-4 py-2 text-center text-sm text-warning">{msgs.join(" · ")}</div>;
}

function CallsLink() {
  const t = useT();
  const unread = useCalls().data?.unread ?? 0;
  return (
    <NavLink to="/calls" className={({ isActive }) => `btn btn-ghost relative ${isActive ? "text-accent" : ""}`}>
      <Phone size={17} />
      <span className="hidden sm:inline">{t("nav.calls")}</span>
      {unread > 0 && (
        <span className="tabular absolute -right-0.5 -top-0.5 min-w-[18px] rounded-full bg-accent px-1 text-center text-[11px] font-semibold leading-[18px] text-white">
          {unread}
        </span>
      )}
    </NavLink>
  );
}

export function AppShell() {
  const t = useT();
  const { theme, language, set } = useSettings();
  useSettingsSync();
  return (
    <div className="flex h-full flex-col">
      <HealthBanner />
      <header className="sticky top-0 z-40 border-b border-line glass">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-2 px-4 sm:px-6">
          <Link to="/" className="mr-auto flex items-center gap-3 rounded-lg font-semibold tracking-tight" aria-label={t("nav.home")}>
            <Logo />
            <span className="text-[17px]">{t("app.name")}</span>
          </Link>
          <NavLink to="/library" className={({ isActive }) => `btn btn-ghost ${isActive ? "text-accent" : ""}`}>
            <Library size={17} />
            <span className="hidden sm:inline">{t("nav.library")}</span>
          </NavLink>
          <CallsLink />
          <button
            className="btn btn-ghost"
            onClick={() => set({ language: language === "ka" ? "en" : "ka" })}
            aria-label={t("nav.language")}
            title={t("nav.language")}
          >
            <Languages size={17} />
            <span className="text-xs font-semibold">{language === "ka" ? "KA" : "EN"}</span>
          </button>
          <button
            className="btn btn-ghost btn-icon"
            onClick={() => set({ theme: theme === "dark" ? "light" : "dark" })}
            aria-label={t("nav.theme")}
            title={t("nav.theme")}
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <UsagePanel />
          <AnswererSettingsButton />
          <SettingsPanel />
          <ShortcutsHelp />
        </div>
      </header>
      <main className="flex min-h-0 flex-1 flex-col">
        <Outlet />
      </main>
      <AnswererSettingsModal />
      <Toasts />
      <LiveRegion />
    </div>
  );
}
