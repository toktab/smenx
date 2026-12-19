import { motion } from "framer-motion";
import { AlertTriangle, Copy, Languages, Loader2, X } from "lucide-react";
import { isAborted, useTranslate, useTranslation } from "../../api/aiHooks";
import { useEffect, useRef } from "react";
import { SlowNotice } from "./SlowNotice";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import { usePlayer } from "../../stores/playerStore";
import { useSettings } from "../../stores/settingsStore";
import { toast } from "../ui/Toasts";

/** Side panel with the English translation (only English for now). */
export function TranslationPanel({ tid, onClose }: { tid: number; onClose: () => void }) {
  const t = useT();
  const lang = "en";
  const aiModel = useSettings((s) => s.ai_model);
  const q = useTranslation(tid, lang, true);
  const run = useTranslate(tid, lang);
  const tr = q.data?.translation;

  const ctrl = useRef<AbortController | null>(null);
  const go = (model: string | null = aiModel) => {
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    run.mutate({ model, signal: c.signal }, { onError: (e) => !isAborted(e) && toast.error(e.message) });
  };
  const cancel = () => {
    ctrl.current?.abort();
    ctrl.current = null;
    run.reset();
  };
  useEffect(() => () => ctrl.current?.abort(), []);
  const copy = () => {
    if (!tr) return;
    navigator.clipboard.writeText(tr.paragraphs.map((p) => (p.speaker ? `${p.speaker}: ${p.text}` : p.text)).join("\n\n"));
    toast.success(t("translate.copy") + " ✓");
  };

  return (
    <motion.aside
      initial={{ opacity: 0, x: 24 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 24 }}
      className="flex min-h-0 w-full flex-col border-l border-border bg-surface lg:w-[420px]"
      aria-label={t("translate.title")}
    >
      <div className="flex items-center gap-2 border-b border-border px-4 py-3">
        <Languages size={16} className="text-accent" />
        <h2 className="text-[15px] font-semibold">{t("translate.title")}</h2>
        <div className="ml-auto flex items-center gap-1">
          {tr && (
            <button className="btn btn-ghost btn-icon h-8 w-8" onClick={copy} title={t("translate.copy")} aria-label={t("translate.copy")}>
              <Copy size={15} />
            </button>
          )}
          <button className="btn btn-ghost btn-icon h-8 w-8" onClick={onClose} title={t("translate.close")} aria-label={t("translate.close")}>
            <X size={15} />
          </button>
        </div>
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {run.isPending ? (
          <div className="flex flex-col items-center gap-3 py-16 text-center text-muted">
            <Loader2 size={22} className="animate-spin text-accent" />
            {t("translate.running")}
            <span className="text-xs">{t("verify.runningHint")}</span>
            <SlowNotice running={run.isPending} onCancel={cancel} onRetry={(m) => go(m)} />
          </div>
        ) : q.isLoading ? (
          <div className="py-16 text-center text-muted">
            <Loader2 size={18} className="mx-auto animate-spin" />
          </div>
        ) : !tr ? (
          <div className="flex flex-col items-center gap-4 py-16 text-center text-muted">
            {t("translate.empty")}
            <button className="btn btn-primary" onClick={() => go()}>
              <Languages size={15} /> {t("translate.run")}
            </button>
          </div>
        ) : (
          <>
            {tr.outdated && (
              <div className="mb-4 flex items-start gap-2 rounded-lg bg-warning/10 p-3 text-[13px] text-warning">
                <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                <div className="flex-1">
                  {t("translate.outdated")}
                  <button className="mt-2 block font-medium underline" onClick={() => go()}>
                    {t("translate.update")}
                  </button>
                </div>
              </div>
            )}
            {tr.paragraphs.map((p, i) => (
              <div key={i} className="mb-5">
                <button
                  className="mb-1 text-xs text-muted hover:text-accent"
                  onClick={() => usePlayer.getState().seek(p.start_ms, true)}
                  title={formatTime(p.start_ms)}
                >
                  {p.speaker ? `${p.speaker} · ` : ""}
                  {formatTime(p.start_ms)}
                </button>
                <p className="m-0 leading-relaxed">{p.text}</p>
              </div>
            ))}
            <div className="mt-6 flex items-center justify-between border-t border-border pt-3 text-xs text-muted">
              <span>{tr.model_id}</span>
              <button className="hover:text-accent" onClick={() => go()}>
                {t("translate.update")}
              </button>
            </div>
          </>
        )}
      </div>
    </motion.aside>
  );
}
