import { AudioLines, Menu, Mic, Phone, Settings, Users } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { api } from "./api/client";
import { useCalls } from "./api/callHooks";
import { useHealth, useServerSettings } from "./api/hooks";
import { AnswererSettingsModal } from "./components/settings/AnswererSettings";
import { Popover } from "./components/ui/Popover";
import { LiveRegion, Toasts } from "./components/ui/Toasts";
import { useT } from "./i18n";
import { SERVER_KEYS, useSettings } from "./stores/settingsStore";

function Logo() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="7" fill="var(--text)" />
      <path d="M9 19v-6M13 22V10M17 20v-8M21 23V9M25 18v-4" stroke="var(--bg)" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

/** Keep theme/lang/font in sync with <html> and with the server's app_settings table. */
function useSettingsSync() {
  const settings = useSettings();
  const server = useServerSettings();
  const loaded = useRef(false);
  // v2 design is white: switch to light once, on the first load after the update (the user can switch back)
  const V2_KEY = "smenx-v2-light";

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
    const firstV2 = !localStorage.getItem(V2_KEY);
    if (firstV2) {
      localStorage.setItem(V2_KEY, "1");
      patch.theme = "light";
    }
    settings.set(patch as any);
    if (firstV2 && server.data.theme !== "light") void api("/settings", { method: "PUT", json: { theme: "light" } }).catch(() => {});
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
  if (health.isError) return <div className="border-b border-[var(--red-line)] bg-[var(--red-soft)] px-4 py-2 text-center text-sm font-semibold text-red">{t("common.backendDown")}</div>;
  const h = health.data;
  if (!h) return null;
  const msgs: string[] = [];
  if (h.db !== "ok") msgs.push(h.db === "no_tables" ? "Database tables missing — run: alembic upgrade head" : "Can't connect to MySQL — check DATABASE_URL in backend/.env");
  if (h.elevenlabs_key !== "set") msgs.push("ElevenLabs API key missing — add ELEVENLABS_API_KEY to backend/.env and restart the backend");
  if (!msgs.length) return null;
  return <div className="border-b border-[var(--orange-line)] bg-[var(--orange-soft)] px-4 py-2 text-center text-sm font-semibold text-orange">{msgs.join(" · ")}</div>;
}

/** Everything used less often, behind one button: recordings, settings, and whether the system is fine. */
function MoreMenu() {
  const t = useT();
  const health = useHealth();
  const h = health.data;
  const ok = !health.isError && h && h.db === "ok" && h.elevenlabs_key === "set";
  return (
    <Popover
      label={t("nav.more")}
      trigger={() => (
        <button type="button" className="btn h-9 px-3 text-sm">
          <Menu size={16} /> <span className="hidden sm:inline">{t("nav.more")}</span>
        </button>
      )}
    >
      {(close) => (
        <>
          <Link to="/recordings" className="menu-item no-underline" onClick={close}>
            <AudioLines size={16} /> {t("nav.library")}
          </Link>
          <Link to="/settings" className="menu-item no-underline" onClick={close}>
            <Settings size={16} /> {t("nav.settings")}
          </Link>
          {(h || health.isError) && (
            <div className="mt-1 flex items-center gap-2.5 border-t border-line px-2.5 pb-1 pt-2.5 text-xs text-muted">
              <span className="mx-1 h-2 w-2 rounded-full" style={{ background: ok ? "#16a34a" : "#d97706" }} />
              {ok ? t("app.ready") : t("app.notReady")}
            </div>
          )}
        </>
      )}
    </Popover>
  );
}

const navClass = ({ isActive }: { isActive: boolean }) => `tab !h-14 text-sm ${isActive ? "on" : ""}`;

/** The frame around every page: a top bar with Clients and Calls (the rest is under More) and the page below. */
export function Layout() {
  const t = useT();
  const unreadCalls = useCalls().data?.unread ?? 0;
  useSettingsSync();
  return (
    <div className="flex h-full flex-col">
      <HealthBanner />
      <header className="sticky top-0 z-40 border-b border-line bg-[var(--bg)]">
        <nav className="flex h-14 items-center gap-4 px-4 sm:gap-7 sm:px-6" aria-label={t("app.name")}>
          <Link to="/" className="hidden h-7 shrink-0 items-center gap-2.5 border-r border-line pr-4 font-bold tracking-tight sm:flex" aria-label={t("nav.people")}>
            <Logo />
            <span className="text-base">{t("app.name")}</span>
          </Link>
          <div className="flex min-w-0 items-stretch gap-4 self-stretch overflow-x-auto scroll-none sm:gap-6">
            <NavLink to="/" end className={navClass}>
              <Users size={17} className="hidden sm:block" />
              {t("nav.people")}
            </NavLink>
            <NavLink to="/calls" className={navClass}>
              <Phone size={17} className="hidden sm:block" />
              {t("nav.calls")}
              {unreadCalls > 0 && <span className="count tabular">{unreadCalls}</span>}
            </NavLink>
          </div>
          {/* Test call: its own page in a new tab, so it can also be opened on a phone */}
          <Link to="/test" target="_blank" className="btn ml-auto h-9 shrink-0 gap-1.5 px-3 text-sm" title={t("nav.testHint")} aria-label={t("nav.test")}>
            <Mic size={16} />
            <span className="hidden sm:inline">{t("nav.test")}</span>
          </Link>
          <MoreMenu />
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
