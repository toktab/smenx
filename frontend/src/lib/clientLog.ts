/** Sends website errors to the backend log file (backend/logs/backend.log), so problems can be found later. */
let sent = 0;

export function logToServer(level: "error" | "warn", message: string, stack?: string) {
  if (sent++ > 50) return; // never flood the log from one open page
  try {
    void fetch("/api/client-log", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level, message: message.slice(0, 4000), stack: stack?.slice(0, 20000), url: location.pathname + location.search }),
      keepalive: true,
    }).catch(() => {});
  } catch {
    // logging must never break the page
  }
}

export function installClientLog() {
  window.addEventListener("error", (e) => logToServer("error", e.message || "page error", e.error?.stack));
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason;
    logToServer("error", r?.message ? `unhandled: ${r.message}` : `unhandled: ${String(r)}`, r?.stack);
  });
}
