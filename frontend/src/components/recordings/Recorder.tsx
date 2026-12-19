import { AnimatePresence, motion } from "framer-motion";
import { Mic, MicOff, Pause, Play, Square, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useHealth } from "../../api/hooks";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import { LevelMeter } from "./LevelMeter";
import { toast } from "../ui/Toasts";
import { useUploader } from "./UploadDropzone";

type Phase = "idle" | "requesting" | "recording" | "paused" | "review" | "denied" | "nomic" | "unsupported";

function pickMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return "";
}

const extFor = (mime: string) => (mime.includes("webm") ? "webm" : mime.includes("mp4") ? "m4a" : mime.includes("ogg") ? "ogg" : "webm");

/** Microphone recorder. Shown inline on the Recordings page; onClose returns to the list. */
export function Recorder({ onClose }: { onClose: () => void }) {
  const t = useT();
  const health = useHealth();
  const maxMs = (health.data?.max_recording_minutes ?? 120) * 60_000;
  const { start: upload, progress, dialog } = useUploader();

  const [phase, setPhase] = useState<Phase>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [silent, setSilent] = useState(false);
  const [warned, setWarned] = useState(false);
  const [take, setTake] = useState<{ blob: Blob; url: string; mime: string } | null>(null);
  const [name, setName] = useState("");
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null);

  const rec = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  const chunks = useRef<Blob[]>([]);
  const clock = useRef({ base: 0, startedAt: 0 });
  const quietSince = useRef<number | null>(null);

  const now = () => clock.current.base + (clock.current.startedAt ? performance.now() - clock.current.startedAt : 0);

  const releaseMic = useCallback(() => {
    stream.current?.getTracks().forEach((tr) => tr.stop()); // turns off the browser mic indicator
    stream.current = null;
    void ctx.current?.close().catch(() => {});
    ctx.current = null;
    setAnalyser(null);
  }, []);

  useEffect(() => () => {
    try {
      if (rec.current && rec.current.state !== "inactive") rec.current.stop();
    } catch {
      /* ignore */
    }
    releaseMic();
  }, [releaseMic]);

  useEffect(() => () => {
    if (take) URL.revokeObjectURL(take.url);
  }, [take]);

  const begin = async () => {
    const mime = pickMime();
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") return setPhase("unsupported");
    setPhase("requesting");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      stream.current = s;
      const ac = new AudioContext();
      const src = ac.createMediaStreamSource(s);
      const an = ac.createAnalyser();
      an.fftSize = 1024;
      src.connect(an);
      ctx.current = ac;
      setAnalyser(an);

      const r = new MediaRecorder(s, mime ? { mimeType: mime } : undefined);
      chunks.current = [];
      r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      r.onstop = () => {
        const type = r.mimeType || mime || "audio/webm";
        const blob = new Blob(chunks.current, { type });
        setTake({ blob, url: URL.createObjectURL(blob), mime: type });
        setPhase("review");
        releaseMic();
      };
      r.start(1000); // chunks every second: safer if the tab crashes
      rec.current = r;
      clock.current = { base: 0, startedAt: performance.now() };
      quietSince.current = performance.now();
      setElapsed(0);
      setSilent(false);
      setWarned(false);
      setName(t("rec.title") + " " + new Date().toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" }));
      setPhase("recording");
    } catch (e: any) {
      releaseMic();
      if (e?.name === "NotAllowedError" || e?.name === "SecurityError") setPhase("denied");
      else if (e?.name === "NotFoundError" || e?.name === "OverconstrainedError") setPhase("nomic");
      else {
        setPhase("nomic");
        toast.error(String(e?.message ?? e));
      }
    }
  };

  // timer, silence detection, max length
  useEffect(() => {
    if (phase !== "recording") return;
    const buf = new Uint8Array(1024);
    const id = setInterval(() => {
      const ms = now();
      setElapsed(ms);
      if (analyser) {
        analyser.getByteTimeDomainData(buf);
        let peak = 0;
        for (let i = 0; i < buf.length; i++) peak = Math.max(peak, Math.abs(buf[i] - 128));
        if (peak > 3) {
          quietSince.current = performance.now();
          setSilent(false);
        } else if (quietSince.current && performance.now() - quietSince.current > 10_000) setSilent(true);
      }
      if (!warned && ms >= maxMs - 5 * 60_000) {
        setWarned(true);
        toast.info(t("rec.limitWarn"));
      }
      if (ms >= maxMs) {
        toast.info(t("rec.limitReached"));
        stop();
      }
    }, 200);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, analyser, warned, maxMs]);

  const pause = () => {
    if (rec.current?.state !== "recording") return;
    rec.current.pause();
    clock.current = { base: now(), startedAt: 0 };
    setPhase("paused");
  };
  const resume = () => {
    if (rec.current?.state !== "paused") return;
    rec.current.resume();
    clock.current.startedAt = performance.now();
    quietSince.current = performance.now();
    setPhase("recording");
  };
  const stop = () => {
    if (!rec.current || rec.current.state === "inactive") return;
    setElapsed(now());
    clock.current = { base: now(), startedAt: 0 };
    rec.current.stop();
  };
  const discard = () => {
    if (rec.current && rec.current.state !== "inactive") {
      rec.current.onstop = null;
      rec.current.stop();
    }
    releaseMic();
    if (take) URL.revokeObjectURL(take.url);
    setTake(null);
    setElapsed(0);
    setPhase("idle");
  };
  const save = async () => {
    if (!take) return;
    const ok = await upload(take.blob, { filename: `recording.${extFor(take.mime)}`, title: name.trim() || undefined, source: "recording" });
    if (ok) setTake(null);
  };

  const recording = phase === "recording" || phase === "paused";

  if (phase === "denied" || phase === "nomic" || phase === "unsupported") {
    return (
      <div className="card mx-auto max-w-lg p-8 text-center">
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-surface-2 text-danger">
          <MicOff size={26} />
        </div>
        <h2 className="mb-2 text-xl">{phase === "denied" ? t("rec.denied") : phase === "nomic" ? t("rec.noMic") : t("rec.unsupported")}</h2>
        {phase !== "unsupported" && <p className="mb-6 leading-relaxed text-muted">{phase === "denied" ? t("rec.deniedBody") : t("rec.noMicBody")}</p>}
        <div className="flex justify-center gap-2">
          <button className="btn" onClick={() => setPhase("idle")}>
            {t("rec.tryAgain")}
          </button>
          <button className="btn btn-primary" onClick={onClose}>
            <Upload size={16} /> {t("rec.uploadInstead")}
          </button>
        </div>
      </div>
    );
  }

  if (phase === "review" && take) {
    return (
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="card mx-auto w-full max-w-lg p-8">
        <h2 className="mb-1 text-xl">{t("rec.review")}</h2>
        <p className="tabular mb-5 text-sm text-muted">{formatTime(elapsed)}</p>
        <audio src={take.url} controls className="mb-5 w-full" />
        <label className="mb-6 block">
          <span className="mb-1.5 block text-sm text-muted">{t("rec.name")}</span>
          <input className="input w-full" value={name} onChange={(e) => setName(e.target.value)} maxLength={255} />
        </label>
        {progress !== null && (
          <div className="mb-4 h-1.5 overflow-hidden rounded-full bg-surface-2">
            <div className="h-full bg-accent transition-[width]" style={{ width: `${progress * 100}%` }} />
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn btn-danger" onClick={() => confirm(t("rec.discardConfirm")) && discard()} disabled={progress !== null}>
            <Trash2 size={16} /> {t("rec.discard")}
          </button>
          <button className="btn btn-primary" onClick={save} disabled={progress !== null}>
            {t("rec.save")}
          </button>
        </div>
        {dialog}
      </motion.div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-8">
      <div className="text-sm font-medium text-muted" aria-live="polite">
        {phase === "recording" ? (
          <span className="flex items-center gap-2" style={{ color: "var(--record)" }}>
            <span className="h-2 w-2 animate-pulse rounded-full" style={{ background: "var(--record)" }} /> {t("rec.recording")}
          </span>
        ) : phase === "paused" ? (
          t("rec.paused")
        ) : (
          t("rec.ready")
        )}
      </div>
      <motion.button
        whileTap={{ scale: 0.96 }}
        onClick={phase === "idle" ? begin : phase === "recording" ? pause : phase === "paused" ? resume : undefined}
        disabled={phase === "requesting"}
        className={`relative flex h-36 w-36 items-center justify-center rounded-full text-white shadow-2xl transition-transform ${phase === "recording" ? "record-pulse" : ""}`}
        style={{ background: "var(--record)", boxShadow: "0 18px 50px color-mix(in srgb, var(--record) 35%, transparent)" }}
        aria-label={phase === "idle" ? t("rec.start") : phase === "recording" ? t("rec.pause") : t("rec.resume")}
      >
        {phase === "recording" ? <Pause size={46} /> : phase === "paused" ? <Play size={46} /> : <Mic size={50} />}
      </motion.button>
      <div className="tabular text-5xl font-light tracking-tight">{formatTime(elapsed)}</div>
      <LevelMeter analyser={analyser} active={phase === "recording"} />
      <AnimatePresence>
        {silent && phase === "recording" && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="chip" style={{ color: "var(--warning)" }}>
            {t("rec.silent")}
          </motion.div>
        )}
      </AnimatePresence>
      {recording && (
        <div className="flex gap-2">
          <button className="btn" onClick={phase === "recording" ? pause : resume}>
            {phase === "recording" ? <Pause size={16} /> : <Play size={16} />}
            {phase === "recording" ? t("rec.pause") : t("rec.resume")}
          </button>
          <button className="btn" onClick={stop}>
            <Square size={15} /> {t("rec.stop")}
          </button>
          <button className="btn btn-ghost btn-danger" onClick={discard}>
            <Trash2 size={16} /> {t("rec.discard")}
          </button>
        </div>
      )}
    </div>
  );
}
