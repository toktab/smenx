import { AnimatePresence, motion } from "framer-motion";
import { Clock } from "lucide-react";
import { useEffect, useState } from "react";
import { useAiModels } from "../../api/aiHooks";
import { useT } from "../../i18n";
import { useSettings } from "../../stores/settingsStore";

/** Elapsed seconds since `running` became true (0 when not running). */
export function useElapsed(running: boolean) {
  const [s, setS] = useState(0);
  useEffect(() => {
    if (!running) return setS(0);
    const t0 = Date.now();
    const id = setInterval(() => setS(Math.floor((Date.now() - t0) / 1000)), 1000);
    return () => clearInterval(id);
  }, [running]);
  return s;
}

/**
 * Shown while an AI request runs. After `after` seconds it offers to cancel,
 * or to cancel and retry with another model.
 */
export function SlowNotice({
  running,
  onCancel,
  onRetry,
  after = 15,
  compact = false,
}: {
  running: boolean;
  onCancel: () => void;
  onRetry: (model: string) => void;
  after?: number;
  compact?: boolean;
}) {
  const t = useT();
  const elapsed = useElapsed(running);
  const current = useSettings((s) => s.ai_model);
  const models = useAiModels();
  const providers = models.data?.providers ?? [];
  const list = models.data?.models ?? [];
  const using = current || models.data?.default || "";
  const [pick, setPick] = useState("");
  const show = running && elapsed >= after;
  const pname = (id?: string) => providers.find((p) => p.id === id)?.name ?? id ?? "";
  const groups = [...new Set(list.map((m) => m.provider ?? ""))];

  return (
    <AnimatePresence>
      {show && (
        <motion.div
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 6 }}
          className={`flex flex-wrap items-center gap-2 rounded-lg border border-warning/30 bg-warning/10 text-[13px] ${compact ? "px-3 py-1.5" : "w-full max-w-sm flex-col p-3 text-center"}`}
          role="status"
        >
          <span className="flex items-center gap-1.5 text-warning">
            <Clock size={14} /> {t("slow.title")} <span className="tabular text-xs opacity-80">({elapsed}s)</span>
          </span>
          <div className={`flex flex-wrap items-center gap-2 ${compact ? "" : "justify-center"}`}>
            <button className="btn h-7 px-2.5 text-[13px]" onClick={onCancel}>
              {t("slow.cancel")}
            </button>
            {list.length > 1 && (
              <>
                <select className="input h-7 max-w-[200px] px-1.5 text-[13px]" value={pick} onChange={(e) => setPick(e.target.value)} aria-label={t("slow.other")}>
                  <option value="">{t("slow.other")}</option>
                  {groups.map((g) => (
                    <optgroup key={g} label={pname(g)}>
                      {list
                        .filter((m) => (m.provider ?? "") === g && m.id !== using)
                        .map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.id.includes(":") ? m.id.split(":").slice(1).join(":") : m.id}
                          </option>
                        ))}
                    </optgroup>
                  ))}
                </select>
                <button
                  className="btn btn-primary h-7 px-2.5 text-[13px]"
                  disabled={!pick}
                  onClick={() => {
                    useSettings.getState().set({ ai_model: pick });
                    onRetry(pick);
                    setPick("");
                  }}
                >
                  {t("slow.retry")}
                </button>
              </>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
