import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Bot, Download, Languages, FileAudio, Mic, MoreHorizontal, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { audioUrl, downloadUrl } from "../api/client";
import { useActivateVersion, useRecording, useRename, useRetranscribe, useTranscript } from "../api/hooks";
import { ExportMenu } from "../components/transcript/ExportMenu";
import { PlayerBar } from "../components/transcript/PlayerBar";
import { Popover } from "../components/ui/Popover";
import { StatusChip } from "../components/recordings/RecordingRow";
import { toast, useAnnouncer } from "../components/ui/Toasts";
import { SaveIndicator, Sep, Toolbar } from "../components/transcript/Toolbar";
import { TranscribingState } from "../components/transcript/TranscribingState";
import { TranslationPanel } from "../components/transcript/TranslationPanel";
import { AnswerPanel } from "../components/transcript/AnswerPanel";
import { VerifyButton, VerifyStrip } from "../components/transcript/VerifyPanel";
import { beginEdit, TranscriptView, useSearch, type TranscriptViewHandle } from "../components/transcript/TranscriptView";
import { useT } from "../i18n";
import { formatDate, formatTime } from "../lib/format";
import { usePlaybackSync } from "../lib/usePlaybackSync";
import { selectedRange, useEditor } from "../stores/editorStore";
import { usePlayer } from "../stores/playerStore";
import { useSettings } from "../stores/settingsStore";

function EditableTitle({ id, title }: { id: string; title: string }) {
  const rename = useRename();
  const [v, setV] = useState(title);
  useEffect(() => setV(title), [title]);
  const save = () => {
    const x = v.trim();
    if (x && x !== title) rename.mutate({ id, title: x }, { onError: (e) => toast.error(e.message) });
    else setV(title);
  };
  // inline-grid + invisible mirror: the input is as wide as its text, so buttons can sit right after the name
  return (
    <span className="-mx-1 inline-grid min-w-0 max-w-full">
      <span aria-hidden className="invisible col-start-1 row-start-1 overflow-hidden whitespace-pre px-1 text-2xl font-semibold tracking-tight">
        {v || " "}
      </span>
    <input
      className="col-start-1 row-start-1 w-full min-w-0 truncate rounded-lg bg-transparent px-1 text-2xl font-semibold tracking-tight outline-none transition-colors hover:bg-surface-2 focus:bg-surface-2"
      value={v}
      maxLength={255}
      aria-label="Title"
      onChange={(e) => setV(e.target.value)}
      onBlur={save}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "Escape") {
          setV(title);
          (e.target as HTMLInputElement).blur();
        }
      }}
    />
    </span>
  );
}

const isTyping = (el: EventTarget | null) => {
  const e = el as HTMLElement | null;
  return !!e && (e.tagName === "INPUT" || e.tagName === "TEXTAREA" || e.tagName === "SELECT" || e.isContentEditable);
};

export default function Transcript() {
  const { id } = useParams<{ id: string }>();
  const t = useT();
  const lang = useSettings((s) => s.language);
  const rec = useRecording(id);
  const r = rec.data;
  const tr = useTranscript(id, r?.transcript?.id);
  const retr = useRetranscribe();
  const activate = useActivateVersion();
  const say = useAnnouncer((s) => s.say);
  const view = useRef<TranscriptViewHandle>(null);
  const [side, setSide] = useState<null | "translation" | "answer">(null);
  const [audio, setAudio] = useState<HTMLAudioElement | null>(null);
  const prevStatus = useRef<string | undefined>(undefined);

  // load words into the editor store
  useEffect(() => {
    if (tr.data) useEditor.getState().load(tr.data.transcript.id, tr.data.words);
  }, [tr.data]);
  useEffect(
    () => () => {
      void useEditor.getState().flush();
      usePlayer.setState({ activeIndex: -1, isPlaying: false, autoScroll: true });
      useSearch.getState().set({ open: false, query: "" });
    },
    [id],
  );

  // announce status changes
  useEffect(() => {
    if (prevStatus.current === "transcribing" && r?.status === "ready") {
      say(t("tr.ready"));
      toast.success(t("tr.ready"));
    }
    if (prevStatus.current === "transcribing" && r?.status === "failed") say(t("tr.failed"));
    prevStatus.current = r?.status;
  }, [r?.status, say, t]);

  // audio element wiring
  useEffect(() => {
    usePlayer.getState().setAudio(audio);
    if (audio) {
      const rate = useSettings.getState().playback_rate || 1;
      audio.playbackRate = rate;
      usePlayer.setState({ playbackRate: rate });
    }
    return () => usePlayer.getState().setAudio(null);
  }, [audio]);
  usePlaybackSync(audio);

  // unsaved edits when leaving
  useEffect(() => {
    const h = (e: BeforeUnloadEvent) => {
      if (useEditor.getState().hasUnsaved()) {
        void useEditor.getState().flush();
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, []);

  const jumpTo = useCallback((index: number, seek = true) => {
    const w = useEditor.getState().words[index];
    if (!w) return;
    useEditor.getState().select(w.id);
    if (seek && w.start_ms != null) usePlayer.getState().seek(w.start_ms, false);
    view.current?.scrollToWord(index);
  }, []);

  const nextUncertain = useCallback(() => {
    const ed = useEditor.getState();
    const thr = useSettings.getState().uncertain_threshold;
    const from = ed.selection ? ed.words.findIndex((w) => w.id === ed.selection!.focus) : usePlayer.getState().activeIndex;
    const n = ed.words.length;
    for (let k = 1; k <= n; k++) {
      const i = (from + k + n) % n;
      const w = ed.words[i];
      if (!w.is_deleted && w.logprob != null && w.logprob < thr) {
        if (!useSettings.getState().show_uncertain) useSettings.getState().set({ show_uncertain: true });
        return jumpTo(i);
      }
    }
  }, [jumpTo]);

  // keyboard shortcuts (APP_SPEC 5.7)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const ctrl = e.ctrlKey || e.metaKey;
      if (ctrl && e.key.toLowerCase() === "f") {
        e.preventDefault();
        useSearch.getState().set({ open: true });
        return;
      }
      if (isTyping(e.target) || useEditor.getState().editingId != null) return;
      const p = usePlayer.getState();
      const ed = useEditor.getState();
      if (ctrl && !e.shiftKey && e.key.toLowerCase() === "z") {
        e.preventDefault();
        ed.undo();
      } else if (ctrl && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
        e.preventDefault();
        ed.redo();
      } else if (ctrl || e.altKey) {
        return;
      } else if (e.key === " ") {
        e.preventDefault();
        p.toggle();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        p.skip(-5000);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        p.skip(5000);
      } else if (e.key === "Enter" || e.key === "F2") {
        const sel = selectedRange(ed.words, ed.selection);
        const idx = sel.length ? sel[sel.length - 1] : p.activeIndex;
        const w = ed.words[idx];
        if (w && !w.is_deleted) {
          e.preventDefault();
          if (sel.length > 1) beginEdit(ed.words[sel[0]].id, sel.map((i) => ed.words[i].id));
          else beginEdit(w.id);
        }
      } else if (e.key.toLowerCase() === "n" && !e.shiftKey) {
        e.preventDefault();
        nextUncertain();
      } else if ((e.key === "Delete" || e.key === "Backspace") && ed.selection) {
        e.preventDefault();
        selectedRange(ed.words, ed.selection).forEach((i) => ed.apply({ op: "delete", word_id: ed.words[i].id }));
        ed.select(null);
      } else if (e.key === "Escape") {
        ed.select(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [nextUncertain]);

  if (rec.isError) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8 text-center">
        <p className="text-muted">{(rec.error as any)?.status === 404 ? t("tr.notFound") : t("common.backendDown")}</p>
        <Link className="btn" to="/">
          {t("nav.library")}
        </Link>
      </div>
    );
  }
  if (!r) {
    return (
      <div className="mx-auto w-full max-w-[720px] space-y-4 px-4 py-16">
        <div className="shimmer h-8 w-1/2" />
        <div className="shimmer h-5" />
        <div className="shimmer h-5 w-5/6" />
      </div>
    );
  }

  const transcribing = r.status === "transcribing" || r.status === "uploaded";
  const failedNoTranscript = r.status === "failed" && !r.transcript;
  const showTranscript = !!r.transcript && !transcribing;
  const tid = tr.data?.transcript.id;
  const empty = showTranscript && tr.data && tr.data.words.filter((w) => !w.is_deleted).length === 0;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* hidden shared media element; wavesurfer draws on top of it */}
      <audio ref={setAudio} src={audioUrl(r.id)} preload="metadata" className="hidden" />

      <div className="relative z-10 border-b border-line">
        <div className="mx-auto max-w-6xl px-4 pb-3 pt-5 sm:px-6">
          <div className="flex items-start gap-3">
            <div className="min-w-0 flex-1">
              <div className="flex min-w-0 items-center gap-2">
                <EditableTitle id={r.id} title={r.title} />
                {showTranscript && tid != null && (
                  <button
                    className={`ans-btn ${side === "answer" ? "ans-on" : ""}`}
                    onClick={() => setSide((v) => (v === "answer" ? null : "answer"))}
                    aria-pressed={side === "answer"}
                    title={t("ans.title")}
                    aria-label={t("ans.title")}
                  >
                    <Bot size={16} />
                    <Mic size={12} className="ans-mic" />
                  </button>
                )}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
                <span>{formatDate(r.created_at, lang)}</span>
                <span className="tabular">{formatTime(r.duration_ms)}</span>
                <span className="flex items-center gap-1">
                  {r.source === "recording" ? <Mic size={13} /> : <FileAudio size={13} />}
                  {t(r.source === "recording" ? "tr.source.recording" : "tr.source.upload")}
                </span>
                {r.transcript && (
                  <span>
                    {r.transcript.model_id} · {r.transcript.word_count} {t("tr.words")}
                  </span>
                )}
                {r.versions.length > 1 && (
                  <select
                    className="input h-7 px-2 text-xs"
                    value={r.transcript?.version}
                    onChange={(e) => activate.mutate({ id: r.id, version: +e.target.value })}
                    aria-label={t("tr.version")}
                  >
                    {r.versions.map((v) => (
                      <option key={v.id} value={v.version}>
                        {t("tr.version")} {v.version} · {v.model_id}
                      </option>
                    ))}
                  </select>
                )}
                {r.status !== "ready" && <StatusChip status={r.status} />}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-2 pt-1">
              <a className="btn" href={downloadUrl(r.id)} download title={t("tr.download")}>
                <Download size={16} />
                <span className="hidden sm:inline">{t("tr.download")}</span>
              </a>
              {r.transcript && <ExportMenu tid={r.transcript.id} />}
              <Popover
                label="More"
                trigger={() => (
                  <button className="btn btn-icon" aria-label="More">
                    <MoreHorizontal size={16} />
                  </button>
                )}
              >
                {(close) => (
                  <button
                    className="menu-item"
                    disabled={transcribing}
                    onClick={() => {
                      close();
                      retr.mutate({ id: r.id }, { onError: (e) => toast.error(e.message) });
                    }}
                  >
                    <RefreshCw size={15} /> {t("tr.retranscribe")}
                  </button>
                )}
              </Popover>
            </div>
          </div>
          {showTranscript && (
            <div className="mt-4 flex items-center justify-between gap-3">
              <div className="scroll-none flex min-w-0 items-center gap-1 overflow-x-auto py-0.5">
                <Toolbar onNextUncertain={nextUncertain} onJump={(i) => jumpTo(i, false)} />
                {tid != null && (
                  <>
                    <Sep />
                    <div className="tb-group">
                      <VerifyButton />
                      <button
                        className={`tb-btn ${side === "translation" ? "tb-on" : ""}`}
                        onClick={() => setSide((v) => (v === "translation" ? null : "translation"))}
                        aria-pressed={side === "translation"}
                        title={t("translate.title")}
                      >
                        <Languages size={15} />
                        <span className="hidden md:inline">{t("translate.button")}</span>
                      </button>
                    </div>
                  </>
                )}
              </div>
              <div className="shrink-0">
                <SaveIndicator />
              </div>
            </div>
          )}
        </div>
        {showTranscript && tid != null && <VerifyStrip tid={tid} onJump={(i) => jumpTo(i, false)} />}
      </div>

      {r.status === "failed" && r.transcript && (
        <div className="bg-danger/10 px-4 py-2 text-center text-sm text-danger">
          {t("tr.retranscribeFailed")} {r.error_message}
        </div>
      )}

      {transcribing ? (
        <div className="scroll-thin flex-1 overflow-y-auto">
          <TranscribingState durationMs={r.duration_ms} startedAt={r.updated_at} />
        </div>
      ) : failedNoTranscript ? (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-1 flex-col items-center justify-center gap-4 p-8 text-center">
          <div className="flex h-14 w-14 items-center justify-center rounded-full bg-surface-2 text-danger">
            <AlertTriangle size={26} />
          </div>
          <h2 className="text-xl">{t("tr.failed")}</h2>
          <p className="max-w-md text-muted">{r.error_message}</p>
          <button className="btn btn-primary" onClick={() => retr.mutate({ id: r.id }, { onError: (e) => toast.error(e.message) })}>
            <RefreshCw size={16} /> {t("tr.tryAgain")}
          </button>
        </motion.div>
      ) : empty ? (
        <div className="flex flex-1 items-center justify-center p-8 text-muted">{t("tr.noSpeech")}</div>
      ) : showTranscript && tr.data ? (
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <TranscriptView ref={view} speakers={tr.data.speakers} recordingId={r.id} tid={tr.data.transcript.id} />
          <AnimatePresence>
            {side === "translation" && <TranslationPanel key="tr" tid={tr.data.transcript.id} onClose={() => setSide(null)} />}
            {side === "answer" && <AnswerPanel key="ans" recordingId={r.id} tid={tr.data.transcript.id} onClose={() => setSide(null)} />}
          </AnimatePresence>
        </div>
      ) : (
        <div className="mx-auto w-full max-w-[720px] space-y-4 px-4 py-16">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="shimmer h-5" />
          ))}
        </div>
      )}

      {audio && <PlayerBar audio={audio} recordingId={r.id} durationMs={r.duration_ms} />}
    </div>
  );
}
