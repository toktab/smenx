import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronRight, Loader2, ShieldCheck, Sparkles, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import clsx from "clsx";
import { isAborted, useFlags, usePatchFlag, useVerify as useVerifyMutation } from "../../api/aiHooks";
import { SlowNotice } from "./SlowNotice";
import { useT } from "../../i18n";
import { useEditor } from "../../stores/editorStore";
import { useSettings } from "../../stores/settingsStore";
import { useVerify } from "../../stores/verifyStore";
import { toast } from "../ui/Toasts";

/** Toolbar toggle for verify mode. */
export function VerifyButton() {
  const t = useT();
  const active = useVerify((s) => s.active);
  const count = useVerify((s) => s.byWord.size);
  return (
    <button className={clsx("tb-btn", active && "tb-on")} onClick={() => useVerify.getState().setActive(!active)} aria-pressed={active} title={t("verify.title")}>
      <ShieldCheck size={15} />
      <span className="hidden md:inline">{t("verify.button")}</span>
      {count > 0 && <span className="tb-badge bg-warning/20 text-warning">{count}</span>}
    </button>
  );
}

/** Status strip for verify mode. Lives in the page flow (under the toolbar), so it never covers the text. */
export function VerifyStrip({ tid, onJump }: { tid: number; onJump: (index: number) => void }) {
  const t = useT();
  const active = useVerify((s) => s.active);
  const byWord = useVerify((s) => s.byWord);
  const lang = useSettings((s) => s.language);
  const aiModel = useSettings((s) => s.ai_model);
  const flags = useFlags(tid);
  const run = useVerifyMutation(tid);
  const ran = useRef(false);

  useEffect(() => {
    if (flags.data) useVerify.getState().setFlags(flags.data.flags);
  }, [flags.data]);
  useEffect(() => () => useVerify.getState().setActive(false), []);

  const ctrl = useRef<AbortController | null>(null);
  const start = (model: string | null = aiModel) => {
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    run.mutate(
      { model, reason_lang: lang === "ka" ? "ka" : "en", signal: c.signal },
      { onError: (e) => !isAborted(e) && toast.error(e.message) },
    );
  };
  const cancel = () => {
    ctrl.current?.abort();
    ctrl.current = null;
    run.reset();
  };
  useEffect(() => () => ctrl.current?.abort(), []);
  // first time verify mode is turned on: run the check unless this transcript was already checked
  useEffect(() => {
    if (active && !ran.current && flags.isSuccess && !flags.data?.checked_at) {
      ran.current = true;
      start();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, flags.isSuccess]);

  const open = [...byWord.values()];
  const red = open.filter((f) => f.level === "red").length;
  const yellow = open.length - red;

  const next = () => {
    const words = useEditor.getState().words;
    const ids = new Set(byWord.keys());
    const cur = Math.max(0, words.findIndex((w) => w.id === useEditor.getState().selection?.anchor));
    let i = words.findIndex((w, k) => k > cur && ids.has(w.id));
    if (i < 0) i = words.findIndex((w) => ids.has(w.id));
    if (i >= 0) {
      useEditor.getState().select(words[i].id);
      onJump(i);
    }
  };

  return (
    <AnimatePresence initial={false}>
      {active && (
        <motion.div
          initial={{ opacity: 0, height: 0 }}
          animate={{ opacity: 1, height: "auto" }}
          exit={{ opacity: 0, height: 0 }}
          transition={{ duration: 0.18, ease: "easeOut" }}
          className="overflow-hidden"
        >
          <div className="mx-auto max-w-6xl px-4 pb-3 sm:px-6">
            <div
              className={clsx(
                "flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-accent/25 bg-accent-soft/40 px-3 py-2 text-[13px]",
                run.isPending && "verify-scan",
              )}
            >
              <span className="flex items-center gap-1.5 font-medium">
                <Sparkles size={14} className="text-accent" /> {t("verify.title")}
              </span>
              {run.isPending ? (
                <span className="flex items-center gap-2 text-muted">
                  <Loader2 size={14} className="animate-spin" /> {t("verify.running")}
                </span>
              ) : flags.data?.checked_at || run.isSuccess ? (
                open.length ? (
                  <>
                    <span className="flex items-center gap-3">
                      <span className="flex items-center gap-1.5"><i className="inline-block h-2.5 w-2.5 rounded-sm bg-danger" /> {red} · {t("verify.red")}</span>
                      <span className="flex items-center gap-1.5"><i className="inline-block h-2.5 w-2.5 rounded-sm bg-warning" /> {yellow} · {t("verify.yellow")}</span>
                    </span>
                    <button className="tb-btn" onClick={next}>
                      {t("verify.next")} <ChevronRight size={14} />
                    </button>
                  </>
                ) : (
                  <span className="flex items-center gap-1.5 text-success">
                    <Check size={14} /> {flags.data?.flags.length ? t("verify.done") : t("verify.none")}
                  </span>
                )
              ) : null}
              {run.isPending && <SlowNotice compact running={run.isPending} onCancel={cancel} onRetry={(m) => start(m)} />}
              <span className="ml-auto flex items-center gap-1">
                <button className="tb-btn" disabled={run.isPending} onClick={() => start()}>
                  {t("verify.recheck")}
                </button>
                <button className="tb-btn tb-icon" onClick={() => useVerify.getState().setActive(false)} title={t("verify.exit")} aria-label={t("verify.exit")}>
                  <X size={14} />
                </button>
              </span>
            </div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** Popover over a flagged word: Correct / Not correct -> replace. */
export function FlagPopover({ tid }: { tid: number }) {
  const t = useT();
  const open = useVerify((s) => s.open);
  const patch = usePatchFlag(tid);
  const [replacing, setReplacing] = useState(false);
  const [value, setValue] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: 0, top: 0 });

  const word = useEditor((s) => (open ? s.words.find((w) => w.id === open.flag.word_id) : undefined));

  useEffect(() => {
    setReplacing(false);
    setValue(open?.flag.suggestion || word?.text || "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open?.flag.id]);

  useLayoutEffect(() => {
    if (!open || !box.current) return;
    const w = box.current.offsetWidth, h = box.current.offsetHeight;
    let left = Math.min(Math.max(8, open.x - w / 2), window.innerWidth - w - 8);
    let top = open.y + 8;
    if (top + h > window.innerHeight - 8) top = Math.max(8, open.y - h - 40);
    setPos({ left, top });
  }, [open, replacing]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) useVerify.getState().setOpen(null);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && useVerify.getState().setOpen(null);
    setTimeout(() => window.addEventListener("mousedown", onDown), 0);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!open) return null;
  const f = open.flag;
  const close = () => useVerify.getState().setOpen(null);
  const removeFlag = () => {
    const vs = useVerify.getState();
    const m = new Map(vs.byWord);
    m.delete(f.word_id);
    useVerify.setState({ byWord: m });
  };
  const correct = () => {
    removeFlag();
    useVerify.getState().markOk(f.word_id);
    patch.mutate({ id: f.id, status: "correct" }, { onError: (e) => toast.error(e.message) });
    close();
  };
  const replace = () => {
    const text = value.trim();
    if (!text) return;
    if (word && text !== word.text) useEditor.getState().apply({ op: "replace", word_id: f.word_id, text });
    removeFlag();
    patch.mutate({ id: f.id, status: "replaced" }, { onError: (e) => toast.error(e.message) });
    close();
  };

  return (
    <motion.div
      ref={box}
      initial={{ opacity: 0, y: -4, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.14 }}
      className="fixed z-50 w-[300px] rounded-2xl border border-border bg-surface p-3 shadow-lg"
      style={{ left: pos.left, top: pos.top }}
      role="dialog"
      aria-label={t("verify.title")}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      <div className="mb-2 flex items-center gap-2 text-[13px]">
        <i className={clsx("inline-block h-2.5 w-2.5 rounded-sm", f.level === "red" ? "bg-danger" : "bg-warning")} />
        <span className={f.level === "red" ? "text-danger" : "text-warning"}>{t(f.level === "red" ? "verify.red" : "verify.yellow")}</span>
        <span className="ml-auto truncate font-medium">{word?.text}</span>
      </div>
      {f.reason && <p className="mb-3 text-[13px] leading-snug text-muted">{f.reason}</p>}
      {!replacing ? (
        <div className="flex gap-2">
          <button className="btn flex-1 justify-center border-success/40 text-success hover:bg-success/10" onClick={correct} autoFocus>
            <Check size={15} /> {t("verify.correct")}
          </button>
          <button className="btn flex-1 justify-center border-danger/40 text-danger hover:bg-danger/10" onClick={() => setReplacing(true)}>
            <X size={15} /> {t("verify.notCorrect")}
          </button>
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            replace();
          }}
        >
          <label className="mb-1.5 block text-[13px]">{t("verify.replaceQ")}</label>
          <input
            className="input mb-1 w-full"
            value={value}
            autoFocus
            onFocus={(e) => e.target.select()}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={(e) => e.stopPropagation()}
          />
          {f.suggestion && (
            <div className="mb-2 text-xs text-muted">
              {t("verify.suggestion")}: <button type="button" className="text-accent hover:underline" onClick={() => setValue(f.suggestion!)}>{f.suggestion}</button>
            </div>
          )}
          <div className="mt-2 flex justify-end gap-2">
            <button type="button" className="btn btn-ghost" onClick={() => setReplacing(false)}>
              {t("common.cancel")}
            </button>
            <button type="submit" className="btn btn-primary" disabled={!value.trim()}>
              {t("verify.replace")}
            </button>
          </div>
        </form>
      )}
    </motion.div>
  );
}
