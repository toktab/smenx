import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Bot, ExternalLink, Loader2, Pause, Play, RefreshCw, Settings2, Sparkles, Square, User, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { isAborted } from "../../api/aiHooks";
import { ttsUrl, useAnswers, useMakeAnswers } from "../../api/answerHooks";
import { audioUrl } from "../../api/client";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import { usePlayer } from "../../stores/playerStore";
import { useSettings } from "../../stores/settingsStore";
import { useAnswererSettings } from "../settings/AnswererSettings";
import { SlowNotice } from "./SlowNotice";
import { toast } from "../ui/Toasts";

/** One line of the conversation: what the client said, or what the AI would say. */
type Line =
  | { key: string; who: "client"; text: string; speaker: string | null; start_ms: number; end_ms: number }
  | { key: string; who: "ai"; text: string; kind: "greeting" | "reply" | "closing" };

/**
 * The AI answerer conversation: client turns (play = that part of the recording) and the
 * AI's replies (play = spoken with ElevenLabs). "Play conversation" plays everything in order.
 */
export function AnswerConversation({
  recordingId,
  tid,
  mode,
  onClose,
}: {
  recordingId: string;
  tid: number;
  mode: "side" | "page";
  onClose?: () => void;
}) {
  const t = useT();
  const aiModel = useSettings((s) => s.ai_model);
  const q = useAnswers(tid);
  const make = useMakeAnswers(tid);
  const a = q.data?.answers;

  // ---------------------------------------------------------------- generate (cancellable)
  const ctrl = useRef<AbortController | null>(null);
  const go = (model: string | null = aiModel) => {
    ctrl.current?.abort();
    const c = new AbortController();
    ctrl.current = c;
    make.mutate({ model, signal: c.signal }, { onError: (e) => !isAborted(e) && toast.error(e.message) });
  };
  const cancel = () => {
    ctrl.current?.abort();
    ctrl.current = null;
    make.reset();
  };
  useEffect(() => () => ctrl.current?.abort(), []);
  // first open: generate automatically if there is nothing yet
  const auto = useRef(false);
  useEffect(() => {
    if (!auto.current && q.isSuccess && !a && !make.isPending) {
      auto.current = true;
      go();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.isSuccess, a]);

  const lines: Line[] = [];
  if (a) {
    if (a.greeting) lines.push({ key: "g", who: "ai", text: a.greeting, kind: "greeting" });
    a.turns.forEach((x, i) => {
      lines.push({ key: `c${i}`, who: "client", text: x.source, speaker: x.speaker, start_ms: x.start_ms, end_ms: x.end_ms });
      if (x.reply) lines.push({ key: `a${i}`, who: "ai", text: x.reply, kind: "reply" });
    });
    if (a.closing) lines.push({ key: "z", who: "ai", text: a.closing, kind: "closing" });
  }

  // ---------------------------------------------------------------- audio
  const audio = useRef<HTMLAudioElement | null>(null);
  const stopAt = useRef<number | null>(null);
  const queue = useRef<Line[] | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const [loading, setLoading] = useState<string | null>(null);
  const [auto_, setAuto] = useState(false);

  const stop = useCallback(() => {
    queue.current = null;
    setAuto(false);
    stopAt.current = null;
    audio.current?.pause();
    setPlaying(null);
    setLoading(null);
  }, []);

  const playLine = useCallback(
    async (l: Line) => {
      const el = audio.current;
      if (!el) return;
      usePlayer.getState().audio?.pause(); // don't talk over the main player
      el.pause();
      setPlaying(null);
      try {
        if (l.who === "client") {
          stopAt.current = l.end_ms / 1000;
          const src = audioUrl(recordingId);
          if (!el.src.endsWith(src)) {
            el.src = src;
            await new Promise<void>((res) => el.addEventListener("loadedmetadata", () => res(), { once: true }));
          }
          el.currentTime = l.start_ms / 1000;
        } else {
          stopAt.current = null;
          setLoading(l.key);
          el.src = await ttsUrl(l.text);
          setLoading(null);
        }
        await el.play();
        setPlaying(l.key);
      } catch (e) {
        setLoading(null);
        stop();
        toast.error((e as Error).message);
      }
    },
    [recordingId, stop],
  );

  const next = useCallback(() => {
    const qd = queue.current;
    if (!qd || !qd.length) return stop();
    const [head, ...rest] = qd;
    queue.current = rest;
    void playLine(head);
  }, [playLine, stop]);

  useEffect(() => {
    const el = new Audio();
    el.preload = "auto";
    audio.current = el;
    const onTime = () => {
      if (stopAt.current != null && el.currentTime >= stopAt.current) {
        el.pause();
        onEnd();
      }
    };
    const onEnd = () => {
      setPlaying(null);
      if (queue.current) next();
    };
    el.addEventListener("timeupdate", onTime);
    el.addEventListener("ended", onEnd);
    return () => {
      el.pause();
      el.removeEventListener("timeupdate", onTime);
      el.removeEventListener("ended", onEnd);
    };
  }, [next]);

  const toggleLine = (l: Line) => {
    if (playing === l.key || loading === l.key) return stop();
    queue.current = null;
    setAuto(false);
    void playLine(l);
  };
  const playAll = () => {
    if (auto_) return stop();
    setAuto(true);
    const start = lines.findIndex((l) => l.key === playing);
    queue.current = lines.slice(Math.max(0, start));
    next();
  };

  // keep the current line in view while the conversation plays
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!playing) return;
    list.current?.querySelector(`[data-line="${playing}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [playing]);

  const openTab = () => {
    stop();
    window.open(`/r/${recordingId}/answer`, "_blank", "noopener");
  };

  const isPage = mode === "page";
  return (
    <div className={clsx("flex min-h-0 flex-1 flex-col", isPage && "mx-auto w-full max-w-3xl")}>
      {/* header */}
      <div className={clsx("flex items-center gap-2 border-b border-border py-3", isPage ? "px-1" : "px-4")}>
        <span className="relative flex h-8 w-8 items-center justify-center rounded-xl bg-accent-soft text-accent">
          <Bot size={16} />
        </span>
        <div className="min-w-0">
          <h2 className="text-[15px] font-semibold leading-tight">{t("ans.title")}</h2>
          {a && <div className="truncate text-[11px] text-muted">{a.model_id}</div>}
        </div>
        <div className="ml-auto flex items-center gap-1">
          {a && lines.length > 0 && (
            <button className={clsx("tb-btn", auto_ && "tb-on")} onClick={playAll} title={t("ans.playAll")}>
              {auto_ ? <Square size={13} /> : <Play size={14} />}
              <span className="hidden sm:inline">{auto_ ? t("ans.stop") : t("ans.playAll")}</span>
            </button>
          )}
          <button className="tb-btn tb-icon" onClick={() => useAnswererSettings.getState().set(true)} title={t("ans.settings")} aria-label={t("ans.settings")}>
            <Settings2 size={15} />
          </button>
          {a && (
            <button className="tb-btn tb-icon" disabled={make.isPending} onClick={() => go()} title={t("ans.regenerate")} aria-label={t("ans.regenerate")}>
              <RefreshCw size={14} className={make.isPending ? "animate-spin" : ""} />
            </button>
          )}
          {!isPage && (
            <>
              <button className="tb-btn tb-icon" onClick={openTab} title={t("ans.openTab")} aria-label={t("ans.openTab")}>
                <ExternalLink size={15} />
              </button>
              <button className="tb-btn tb-icon" onClick={onClose} title={t("common.close")} aria-label={t("common.close")}>
                <X size={15} />
              </button>
            </>
          )}
        </div>
      </div>

      {/* body */}
      <div ref={list} className={clsx("scroll-thin min-h-0 flex-1 overflow-y-auto py-4", isPage ? "px-1" : "px-4")}>
        {make.isPending ? (
          <div className="flex flex-col items-center gap-3 py-16 text-center text-muted">
            <div className="relative">
              <Sparkles size={22} className="animate-pulse text-accent" />
            </div>
            {t("ans.thinking")}
            <SlowNotice running={make.isPending} onCancel={cancel} onRetry={(m) => go(m)} />
          </div>
        ) : q.isLoading ? (
          <div className="py-16 text-center text-muted">
            <Loader2 size={18} className="mx-auto animate-spin" />
          </div>
        ) : !a ? (
          <div className="flex flex-col items-center gap-4 py-16 text-center text-muted">
            {t("ans.empty")}
            <button className="btn btn-primary" onClick={() => go()}>
              <Sparkles size={15} /> {t("ans.generate")}
            </button>
          </div>
        ) : (
          <>
            {a.outdated && (
              <div className="mb-4 flex items-start gap-2 rounded-xl bg-warning/10 p-3 text-[13px] text-warning">
                <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                <div className="flex-1">
                  {t("ans.outdated")}
                  <button className="mt-1.5 block font-medium underline" onClick={() => go()}>
                    {t("ans.regenerate")}
                  </button>
                </div>
              </div>
            )}
            <div className="space-y-3">
              <AnimatePresence initial={false}>
                {lines.map((l, i) => (
                  <motion.div
                    key={l.key}
                    data-line={l.key}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.2, delay: Math.min(i, 12) * 0.03 }}
                    className={clsx("flex gap-2.5", l.who === "ai" && "flex-row-reverse")}
                  >
                    <button
                      className={clsx(
                        "mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition-colors",
                        playing === l.key
                          ? "bg-accent text-white"
                          : l.who === "ai"
                            ? "bg-accent-soft text-accent hover:bg-accent hover:text-white"
                            : "bg-surface-2 text-muted hover:text-fg",
                      )}
                      onClick={() => toggleLine(l)}
                      aria-label={playing === l.key ? t("ans.stop") : t("ans.play")}
                      title={l.who === "ai" ? t("ans.playAi") : t("ans.playClient")}
                    >
                      {loading === l.key ? (
                        <Loader2 size={14} className="animate-spin" />
                      ) : playing === l.key ? (
                        <Pause size={14} />
                      ) : (
                        <Play size={14} className="translate-x-px" />
                      )}
                    </button>
                    <div
                      className={clsx(
                        "max-w-[85%] rounded-2xl px-3.5 py-2.5 transition-shadow",
                        l.who === "ai" ? "rounded-tr-md bg-accent-soft" : "rounded-tl-md bg-surface-2",
                        playing === l.key && "shadow-[0_0_0_2px_var(--accent)]",
                      )}
                    >
                      <div className={clsx("mb-0.5 flex items-center gap-1.5 text-[11px] font-medium", l.who === "ai" ? "justify-end text-accent" : "text-muted")}>
                        {l.who === "client" ? (
                          <>
                            <User size={11} /> {l.speaker ?? t("ans.client")} · {formatTime(l.start_ms)}
                          </>
                        ) : (
                          <>
                            {l.kind === "greeting" ? t("ans.greetingLabel") : l.kind === "closing" ? t("ans.closingLabel") : ""} <Bot size={11} /> AI
                          </>
                        )}
                      </div>
                      <p className={clsx("m-0 leading-relaxed", isPage ? "text-[17px]" : "text-[15px]")}>{l.text}</p>
                    </div>
                  </motion.div>
                ))}
              </AnimatePresence>
            </div>
            <p className="mt-6 text-center text-[11px] text-muted">{t("ans.ttsNote")}</p>
          </>
        )}
      </div>
    </div>
  );
}
