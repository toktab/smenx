import clsx from "clsx";
import { Bot, Pause, Play, User, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { Call, CallTurn } from "../../api/callHooks";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";

/**
 * Plays a call's stereo recording (client on the left channel, AI on the right) with the
 * conversation following along. Each side can be muted to hear only the other one.
 */
export function useCallPlayer(c: Call) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const graph = useRef<{ ctx: AudioContext; client: GainNode; ai: GainNode } | null>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [mediaDuration, setMediaDuration] = useState(0);
  const [hearClient, setHearClient] = useState(true);
  const [hearAi, setHearAi] = useState(true);
  // a short piece being played (a number moment): its key, and where it stops
  const [snippet, setSnippet] = useState<string | null>(null);
  const stopAt = useRef<number | null>(null);

  // a recording that is still growing (live call) gets a new address each time it changes
  const src = c.has_audio ? `/api/calls/${c.id}/audio?v=${c.audio_bytes ?? 0}` : null;

  useEffect(() => {
    if (!src) return;
    const a = new Audio();
    a.preload = "metadata";
    a.src = src;
    const onTime = () => setTime(a.currentTime);
    const onMeta = () => setMediaDuration(isFinite(a.duration) ? a.duration : 0);
    const onPlay = () => setPlaying(true);
    const onPause = () => {
      setPlaying(false);
      if (audio.current === a) {
        stopAt.current = null;
        setSnippet(null);
      }
    };
    a.addEventListener("timeupdate", onTime);
    a.addEventListener("loadedmetadata", onMeta);
    a.addEventListener("durationchange", onMeta);
    a.addEventListener("play", onPlay);
    a.addEventListener("pause", onPause);
    a.addEventListener("ended", onPause);
    // keep the position when a live recording is reloaded
    const keep = audio.current?.currentTime ?? 0;
    const wasPlaying = audio.current ? !audio.current.paused : false;
    audio.current?.pause();
    if (keep) a.currentTime = keep;
    audio.current = a;
    if (graph.current) connect(a, graph.current);
    if (wasPlaying) void a.play();
    return () => {
      a.pause();
      a.removeEventListener("timeupdate", onTime);
      a.removeEventListener("loadedmetadata", onMeta);
      a.removeEventListener("durationchange", onMeta);
      a.removeEventListener("play", onPlay);
      a.removeEventListener("pause", onPause);
      a.removeEventListener("ended", onPause);
    };
  }, [src]);

  useEffect(
    () => () => {
      void graph.current?.ctx.close();
      graph.current = null;
    },
    [],
  );

  useEffect(() => {
    if (graph.current) {
      graph.current.client.gain.value = hearClient ? 1 : 0;
      graph.current.ai.gain.value = hearAi ? 1 : 0;
    }
  }, [hearClient, hearAi]);

  const ensureGraph = useCallback(() => {
    if (graph.current || !audio.current) return;
    const ctx = new AudioContext();
    const client = ctx.createGain();
    const ai = ctx.createGain();
    client.gain.value = hearClient ? 1 : 0;
    ai.gain.value = hearAi ? 1 : 0;
    // each side is mono: the destination plays it on both speakers
    client.connect(ctx.destination);
    ai.connect(ctx.destination);
    graph.current = { ctx, client, ai };
    connect(audio.current, graph.current);
  }, [hearClient, hearAi]);

  // stop a snippet exactly at its end (timeupdate comes only about 4 times a second)
  useEffect(() => {
    if (snippet == null) return;
    let raf = 0;
    const tick = () => {
      const a = audio.current;
      if (a && stopAt.current != null && a.currentTime >= stopAt.current) {
        a.pause();
        return;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [snippet]);

  const toggle = useCallback(() => {
    const a = audio.current;
    if (!a) return;
    stopAt.current = null;
    setSnippet(null);
    ensureGraph();
    void graph.current?.ctx.resume();
    if (a.paused) void a.play();
    else a.pause();
  }, [ensureGraph]);

  const seek = useCallback(
    (t: number, play = false) => {
      const a = audio.current;
      if (!a) return;
      stopAt.current = null;
      setSnippet(null);
      a.currentTime = Math.max(0, t);
      setTime(a.currentTime);
      if (play && a.paused) toggle();
    },
    [toggle],
  );

  /** Plays only start..end (with a little room around it); the same key again stops it. */
  const playRange = useCallback(
    (key: string, start: number, end: number) => {
      const a = audio.current;
      if (!a) return;
      if (snippet === key && !a.paused) {
        a.pause();
        return;
      }
      ensureGraph();
      void graph.current?.ctx.resume();
      a.currentTime = Math.max(0, start - SNIPPET_BEFORE_S);
      setTime(a.currentTime);
      stopAt.current = end + SNIPPET_AFTER_S;
      setSnippet(key);
      void a.play();
    },
    [ensureGraph, snippet],
  );

  const lastTurnEnd = Math.max(0, ...(c.transcript ?? []).map((t) => t.end ?? t.start ?? 0));
  const duration = Math.max(mediaDuration, lastTurnEnd, c.duration_s ?? 0);
  return { hasAudio: !!src, playing, time, duration, toggle, seek, playRange, snippet, hearClient, setHearClient, hearAi, setHearAi };
}

const SNIPPET_BEFORE_S = 0.4; // word times can be a little late: start a bit earlier
const SNIPPET_AFTER_S = 0.6;

const sources = new WeakMap<HTMLAudioElement, MediaElementAudioSourceNode>();

function connect(a: HTMLAudioElement, g: { ctx: AudioContext; client: GainNode; ai: GainNode }) {
  if (sources.has(a)) return;
  const source = g.ctx.createMediaElementSource(a);
  sources.set(a, source);
  const split = g.ctx.createChannelSplitter(2);
  source.connect(split);
  split.connect(g.client, 0); // left = client
  split.connect(g.ai, 1); // right = AI
}

export type CallPlayerState = ReturnType<typeof useCallPlayer>;

/** simple: only play and the position, without the buttons that mute one side. */
export function CallPlayerBar({ p, simple }: { p: CallPlayerState; simple?: boolean }) {
  const t = useT();
  if (!p.hasAudio) return <p className="text-sm text-muted">{t("calls.noAudio")}</p>;
  return (
    <div className="card flex flex-wrap items-center gap-3 p-3">
      <button className="btn btn-primary btn-icon" onClick={p.toggle} aria-label={p.playing ? t("calls.pause") : t("calls.play")} title={p.playing ? t("calls.pause") : t("calls.play")}>
        {p.playing ? <Pause size={18} /> : <Play size={18} />}
      </button>
      <span className="tabular w-24 text-sm text-muted">
        {formatTime(p.time * 1000)} / {formatTime(p.duration * 1000)}
      </span>
      <input
        type="range"
        className="min-w-40 flex-1 accent-[var(--accent)]"
        min={0}
        max={Math.max(p.duration, 0.1)}
        step={0.1}
        value={Math.min(p.time, p.duration)}
        onChange={(e) => p.seek(Number(e.target.value))}
        aria-label={t("calls.recording")}
      />
      {!simple && <SideToggle on={p.hearClient} onClick={() => p.setHearClient(!p.hearClient)} icon={<User size={15} />} label={t("calls.roleClient")} />}
      {!simple && <SideToggle on={p.hearAi} onClick={() => p.setHearAi(!p.hearAi)} icon={<Bot size={15} />} label={t("calls.roleAi")} />}
    </div>
  );
}

function SideToggle({ on, onClick, icon, label }: { on: boolean; onClick: () => void; icon: React.ReactNode; label: string }) {
  const t = useT();
  return (
    <button
      className={clsx("btn h-8 text-sm", on ? "" : "btn-ghost text-muted line-through")}
      onClick={onClick}
      aria-pressed={on}
      title={on ? t("calls.muteSide", { side: label }) : t("calls.unmuteSide", { side: label })}
    >
      {icon} {label} {on ? <Volume2 size={14} /> : <VolumeX size={14} />}
    </button>
  );
}

/** The turn being heard at `time`: the last one that started at or before it, while it lasts. */
export function activeTurn(turns: CallTurn[], time: number): number {
  let idx = -1;
  turns.forEach((turn, i) => {
    if (turn.start != null && turn.start <= time + 0.15) {
      const end = turn.end ?? turns.slice(i + 1).find((n) => n.start != null)?.start ?? Infinity;
      if (time <= end + 0.3) idx = i;
    }
  });
  return idx;
}
