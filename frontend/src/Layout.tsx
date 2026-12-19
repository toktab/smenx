import { AudioLines, Phone, Settings } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "./api/client";
import { useCalls } from "./api/callHooks";
import { useHealth, useServerSettings } from "./api/hooks";
import { AnswererSettingsModal } from "./components/settings/AnswererSettings";
import { LiveRegion, Toasts } from "./components/ui/Toasts";
import { useT } from "./i18n";
import { SERVER_KEYS, useSettings } from "./stores/settingsStore";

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

const navClass = ({ isActive }: { isActive: boolean }) => `btn btn-ghost relative ${isActive ? "text-accent" : ""}`;

/** The frame around every page: a top bar with three links (Recordings, Calls, Settings) and the page below. */
export function Layout() {
  const t = useT();
  const unreadCalls = useCalls().data?.unread ?? 0;
  const { pathname } = useLocation();
  const onRecordings = pathname === "/" || pathname.startsWith("/r/");
  useSettingsSync();
  return (
    <div className="flex h-full flex-col">
      <HealthBanner />
      <header className="sticky top-0 z-40 border-b border-line glass">
        <nav className="mx-auto flex h-16 max-w-6xl items-center gap-1 px-4 sm:px-6">
          <Link to="/" className="mr-auto flex items-center gap-3 rounded-lg font-semibold tracking-tight" aria-label={t("nav.library")}>
            <Logo />
            <span className="text-[17px]">{t("app.name")}</span>
          </Link>
          <NavLink to="/" className={() => navClass({ isActive: onRecordings })}>
            <AudioLines size={17} />
            <span className="hidden sm:inline">{t("nav.library")}</span>
          </NavLink>
          <NavLink to="/calls" className={navClass}>
            <Phone size={17} />
            <span className="hidden sm:inline">{t("nav.calls")}</span>
            {unreadCalls > 0 && (
              <span className="tabular absolute -right-0.5 -top-0.5 min-w-[18px] rounded-full bg-accent px-1 text-center text-[11px] font-semibold leading-[18px] text-white">
                {unreadCalls}
              </span>
            )}
          </NavLink>
          <NavLink to="/settings" className={navClass}>
            <Settings size={17} />
            <span className="hidden sm:inline">{t("nav.settings")}</span>
          </NavLink>
        </nav>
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
