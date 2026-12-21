import clsx from "clsx";
import { ArrowLeft, Mic, PhoneOff, Volume2 } from "lucide-react";
import {
  createAudioAnalyser,
  Room,
  RoomEvent,
  Track,
  type LocalAudioTrack,
  type Participant,
  type RemoteParticipant,
  type RemoteTrack,
} from "livekit-client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useNoiseSetting } from "../api/answerHooks";
import { api } from "../api/client";
import { NoiseFilterControl } from "../components/settings/NoiseFilter";
import { useT, type TKey } from "../i18n";

/**
 * Test call: talk to the phone agent from this browser, exactly like start-console.bat, but through the
 * browser microphone, so it works on a phone held to the ear. The browser joins a LiveKit room of its own and
 * LiveKit sends the running phone agent (start-agent.bat) into it: same AI, same checks, and the call is saved
 * in Calls as "Web test" with its recording, number moments and call note.
 *
 * The agent sends what happens as it happens (phone_agent/live_feed.py): what speech recognition heard, the
 * mark of each finished turn (related / ignored / waiting for the rest of a number), the AI's lines and states.
 */

type Mark = "related" | "ignored" | "number" | "echo";
type Line = { id: number; who: "client" | "ai"; text: string; heard?: string; mark?: Mark; reason?: string; by?: string };
type Phase = "idle" | "connecting" | "waiting" | "live" | "ended" | "error";
type View = "console" | "simple";
type FeedMsg =
  | { t: "heard"; text: string; final: boolean }
  | { t: "turn"; heard: string; mark: Mark; text?: string; reason?: string; by?: string; confidence?: number }
  | { t: "ai"; text: string }
  | { t: "state"; who: "ai" | "client"; state: string }
  | { t: "call"; id: number }
  | { t: "echo"; text: string }
  | { t: "noise"; mode: string; on: boolean; db: number; krisp?: boolean };
type Noise = { mode: string; on: boolean; db: number; krisp?: boolean };

const VIEW_KEY = "smenx-test-view";
const AGENT_WAIT_MS = 25_000;
type Analyser = ReturnType<typeof createAudioAnalyser>;

function clock(s: number) {
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Level bars like the console's meter: redrawn every frame without React re-rendering. */
function Bars({ level, count = 28, className }: { level: () => number; count?: number; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let raf = 0;
    const smooth = new Array(count).fill(0);
    const draw = () => {
      const v = Math.min(1, level() * 3.2);
      const bars = ref.current?.children;
      if (bars) {
        for (let i = 0; i < count; i++) {
          // middle bars move most, the shape wobbles a little like a voice meter
          const shape = 0.35 + 0.65 * Math.sin((Math.PI * (i + 0.5)) / count);
          const wobble = 0.75 + 0.25 * Math.sin(performance.now() / 120 + i * 1.7);
          const target = Math.max(0.06, v * shape * wobble);
          smooth[i] += (target - smooth[i]) * 0.35;
          (bars[i] as HTMLElement).style.transform = `scaleY(${smooth[i].toFixed(3)})`;
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [level, count]);
  return (
    <div ref={ref} className={clsx("flex h-10 items-center gap-[3px]", className)} aria-hidden>
      {Array.from({ length: count }, (_, i) => (
        <span key={i} className="h-full w-[4px] origin-center rounded-full bg-current" style={{ transform: "scaleY(0.06)" }} />
      ))}
    </div>
  );
}

/** Simple view: one circle that grows with the voice (white when you talk, blue when the AI talks). */
function Orb({ level, aiTalking }: { level: () => number; aiTalking: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let raf = 0;
    let s = 0;
    const draw = () => {
      const target = Math.min(1, level() * 3);
      s += (target - s) * 0.25;
      const breathe = 0.03 * Math.sin(performance.now() / 600);
      if (ref.current) ref.current.style.transform = `scale(${(1 + breathe + s * 0.45).toFixed(3)})`;
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [level]);
  return (
    <div className="relative grid h-56 w-56 place-items-center">
      <div
        ref={ref}
        className={clsx(
          "h-40 w-40 rounded-full transition-colors duration-300",
          aiTalking ? "bg-[#3b82f6] shadow-[0_0_80px_#3b82f680]" : "bg-[#f4f4f5] shadow-[0_0_60px_#ffffff40]",
        )}
      />
    </div>
  );
}

function MarkBadge({ line }: { line: Line }) {
  const t = useT();
  if (line.who !== "client") return null;
  const mark = line.mark;
  const label = mark ? t(`test.mark.${mark}` as TKey) : t("test.mark.pending");
  const cls =
    mark === "related"
      ? "border-[#16a34a] text-[#4ade80]"
      : mark === "ignored"
        ? "border-[#d97706] text-[#fbbf24]"
        : mark === "number"
          ? "border-[#2563eb] text-[#60a5fa]"
          : "border-[#3f3f46] text-[#a1a1aa]";
  return (
    <span className={clsx("shrink-0 rounded border px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide", cls)} title={line.reason || undefined}>
      {label}
    </span>
  );
}

function ConsoleLine({ line }: { line: Line }) {
  const t = useT();
  const you = line.who === "client";
  return (
    <div className={clsx("flex gap-3 py-1.5", line.mark === "ignored" && "opacity-75", line.mark === "echo" && "opacity-50")}>
      <span className={clsx("w-12 shrink-0 select-none text-right", you ? "text-[#a1a1aa]" : "text-[#60a5fa]")}>{you ? t("test.you") : "AI"}</span>
      <div className="min-w-0 flex-1">
        <div className="flex items-start gap-3">
          <span className={clsx("min-w-0 flex-1 break-words", you ? "text-[#f4f4f5]" : "text-[#bfdbfe]", (line.mark === "ignored" || line.mark === "echo") && "line-through decoration-[#d97706]/60")}>
            {line.text || "…"}
          </span>
          <MarkBadge line={line} />
        </div>
        {you && line.heard && line.heard !== line.text && (
          <div className="mt-0.5 text-[12px] text-[#71717a]">
            {t("test.heardAs")} “{line.heard}”
          </div>
        )}
        {you && line.reason && line.mark === "ignored" && <div className="mt-0.5 text-[12px] text-[#d97706]">{line.reason}</div>}
      </div>
    </div>
  );
}

export default function TestCallPage() {
  const t = useT();
  const [phase, setPhase] = useState<Phase>("idle");
  const [view, setView] = useState<View>(() => (localStorage.getItem(VIEW_KEY) === "simple" ? "simple" : "console"));
  const [lines, setLines] = useState<Line[]>([]);
  const [said, setSaid] = useState(""); // heard, the turn not finished yet
  const [aiState, setAiState] = useState("initializing");
  const [userState, setUserState] = useState("listening");
  const [callId, setCallId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [needsSound, setNeedsSound] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [noise, setNoise] = useState<Noise | null>(null);
  const noiseSetting = useNoiseSetting();

  const roomRef = useRef<Room | null>(null);
  const micA = useRef<Analyser | null>(null);
  const aiA = useRef<Analyser | null>(null);
  const finals = useRef<string[]>([]);
  const nextId = useRef(1);
  const audioEls = useRef<HTMLMediaElement[]>([]);
  const wake = useRef<{ release: () => Promise<void> } | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const aiTalking = aiState === "speaking";
  const aiTalkingRef = useRef(false);
  aiTalkingRef.current = aiTalking;

  const micLevel = useCallback(() => micA.current?.calculateVolume() ?? 0, []);
  const aiLevel = useCallback(() => aiA.current?.calculateVolume() ?? 0, []);
  const anyLevel = useCallback(() => (aiTalkingRef.current ? aiLevel() : micLevel()), [aiLevel, micLevel]);

  useEffect(() => localStorage.setItem(VIEW_KEY, view), [view]);
  useEffect(() => {
    document.title = `${t("test.title")} · SmenX`;
  }, [t]);
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [lines, said]);
  useEffect(() => {
    if (phase !== "live") return;
    const start = Date.now();
    const id = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(id);
  }, [phase]);

  const cleanup = useCallback(async () => {
    const room = roomRef.current;
    roomRef.current = null;
    micA.current?.cleanup();
    aiA.current?.cleanup();
    micA.current = aiA.current = null;
    audioEls.current.forEach((el) => el.remove());
    audioEls.current = [];
    void wake.current?.release().catch(() => {});
    wake.current = null;
    if (room) await room.disconnect();
  }, []);

  useEffect(() => () => void cleanup(), [cleanup]);

  const onFeed = useCallback((msg: FeedMsg) => {
    switch (msg.t) {
      case "heard":
        if (msg.final) {
          finals.current.push(msg.text);
          setSaid(finals.current.join(" "));
        } else {
          setSaid([...finals.current, msg.text].join(" "));
        }
        break;
      case "turn":
        finals.current = [];
        setSaid("");
        setLines((ls) => [
          ...ls,
          { id: nextId.current++, who: "client", text: msg.text || msg.heard, heard: msg.heard, mark: msg.mark, reason: msg.reason, by: msg.by },
        ]);
        break;
      case "ai":
        setLines((ls) => [...ls, { id: nextId.current++, who: "ai", text: msg.text }]);
        break;
      case "state":
        if (msg.who === "ai") setAiState(msg.state);
        else setUserState(msg.state);
        break;
      case "call":
        setCallId(msg.id);
        break;
      case "echo":
        // the AI's own voice heard back by the microphone: shown dimmed, it was not given to the AI
        setLines((ls) => [...ls, { id: nextId.current++, who: "client", text: msg.text, mark: "echo" }]);
        break;
      case "noise":
        setNoise({ mode: msg.mode, on: msg.on, db: msg.db, krisp: msg.krisp });
        break;
    }
  }, []);

  async function start() {
    setError("");
    setLines([]);
    setSaid("");
    setCallId(null);
    setElapsed(0);
    setAiState("initializing");
    setNoise(null);
    finals.current = [];
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setPhase("error");
      setError(t("test.needHttps"));
      return;
    }
    setPhase("connecting");
    try {
      const { url, token } = await api<{ url: string; token: string; room: string }>("/test-call/token", { method: "POST" });
      const room = new Room({ adaptiveStream: true, dynacast: true });
      roomRef.current = room;

      room.on(RoomEvent.DataReceived, (payload: Uint8Array, _p?: RemoteParticipant, _k?: unknown, topic?: string) => {
        if (topic !== "smenx") return;
        try {
          onFeed(JSON.parse(new TextDecoder().decode(payload)) as FeedMsg);
        } catch {
          /* not ours */
        }
      });
      room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (track.kind !== Track.Kind.Audio) return;
        const el = track.attach();
        el.style.display = "none";
        document.body.appendChild(el);
        audioEls.current.push(el);
        aiA.current?.cleanup();
        aiA.current = createAudioAnalyser(track as never, { cloneTrack: true });
      });
      room.on(RoomEvent.TrackUnsubscribed, (track: RemoteTrack) => {
        track.detach().forEach((el) => el.remove());
      });
      room.on(RoomEvent.ParticipantConnected, (p: Participant) => {
        if (p.identity !== room.localParticipant.identity) setPhase("live");
      });
      room.on(RoomEvent.ParticipantAttributesChanged, (changed: Record<string, string>) => {
        if (changed["lk.agent.state"]) setAiState(changed["lk.agent.state"]);
      });
      room.on(RoomEvent.ParticipantDisconnected, () => {
        // the agent hung up (end_call): the call is being saved
        if (room.remoteParticipants.size === 0) void stop();
      });
      room.on(RoomEvent.AudioPlaybackStatusChanged, () => setNeedsSound(!room.canPlaybackAudio));
      room.on(RoomEvent.Disconnected, () => setPhase((p) => (p === "error" ? p : "ended")));

      await room.connect(url, token);
      await room.startAudio().catch(() => {});
      setNeedsSound(!room.canPlaybackAudio);
      // the browser's own noise suppression follows the noise filter setting: Off sends raw audio, to compare
      const raw = (noiseSetting.data?.mode ?? "auto") === "off";
      await room.localParticipant.setMicrophoneEnabled(true, { echoCancellation: true, noiseSuppression: !raw, autoGainControl: true });
      const mic = room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track as LocalAudioTrack | undefined;
      if (mic) micA.current = createAudioAnalyser(mic, { cloneTrack: true });
      try {
        wake.current = (await (navigator as any).wakeLock?.request("screen")) ?? null;
      } catch {
        /* screen may dim, the call goes on */
      }
      if (room.remoteParticipants.size > 0) setPhase("live");
      else {
        setPhase("waiting");
        setTimeout(() => {
          if (roomRef.current === room && room.remoteParticipants.size === 0) {
            setPhase("error");
            setError(t("test.noAgent"));
            void cleanup();
          }
        }, AGENT_WAIT_MS);
      }
    } catch (e: any) {
      setPhase("error");
      const name = e?.name || "";
      setError(name === "NotAllowedError" ? t("test.micBlocked") : e?.message || String(e));
      await cleanup();
    }
  }

  async function stop() {
    setPhase((p) => (p === "error" ? p : "ended"));
    setSaid("");
    await cleanup();
  }

  const running = phase === "connecting" || phase === "waiting" || phase === "live";
  const status =
    phase === "connecting"
      ? t("test.connecting")
      : phase === "waiting"
        ? t("test.waitingAgent")
        : aiState === "speaking"
          ? t("test.aiSpeaking")
          : aiState === "thinking"
            ? t("test.aiThinking")
            : userState === "speaking"
              ? t("test.youSpeaking")
              : aiState === "initializing"
                ? t("test.starting")
                : t("test.listening");

  const viewSwitch = (
    <div className="inline-flex rounded-lg border border-[#3f3f46] p-0.5 text-[13px] font-semibold" role="radiogroup" aria-label={t("test.view")}>
      {(["console", "simple"] as View[]).map((v) => (
        <button
          key={v}
          role="radio"
          aria-checked={view === v}
          onClick={() => setView(v)}
          className={clsx("rounded-md px-3 py-1.5", view === v ? "bg-[#f4f4f5] text-[#0a0a0a]" : "text-[#a1a1aa] hover:text-white")}
        >
          {t(`test.view.${v}` as TKey)}
        </button>
      ))}
    </div>
  );

  return (
    <div className="flex h-full min-h-[100dvh] flex-col bg-[#0a0a0a] font-mono text-[15px] text-[#e4e4e7]">
      <header className="flex items-center gap-3 border-b border-[#27272a] px-4 py-3">
        <Link to="/calls" className="text-[#a1a1aa] hover:text-white" aria-label={t("test.back")} title={t("test.back")}>
          <ArrowLeft size={18} />
        </Link>
        <span className="truncate font-sans font-bold tracking-tight text-white">{t("test.title")}</span>
        {phase === "live" && <span className="tabular shrink-0 whitespace-nowrap text-[13px] text-[#a1a1aa]">● {clock(elapsed)}</span>}
        <div className="ml-auto shrink-0">{viewSwitch}</div>
      </header>

      {!running && (
        <div className="flex flex-1 flex-col items-center justify-center gap-6 px-6 py-10 text-center font-sans">
          {phase === "ended" ? (
            <>
              <p className="text-lg font-semibold text-white">{t("test.ended")}</p>
              <p className="max-w-md text-sm text-[#a1a1aa]">{t("test.endedHint")}</p>
              <Link to={callId ? `/calls?id=${callId}` : "/calls"} className="text-sm font-semibold text-[#60a5fa] underline underline-offset-4">
                {t("test.openCall")}
              </Link>
            </>
          ) : (
            <p className="max-w-md text-sm leading-relaxed text-[#a1a1aa]">{t("test.intro")}</p>
          )}
          {error && <p className="max-w-md rounded-lg border border-[#7f1d1d] bg-[#450a0a] px-4 py-3 text-sm text-[#fecaca]">{error}</p>}
          <button
            onClick={() => void start()}
            className="grid h-28 w-28 place-items-center rounded-full bg-[#16a34a] text-lg font-bold text-white shadow-[0_0_40px_#16a34a60] transition-transform hover:scale-105 active:scale-95"
          >
            {phase === "ended" || phase === "error" ? t("test.again") : t("test.start")}
          </button>
          <NoiseFilterControl dark compact />
          <p className="max-w-md text-[12px] leading-relaxed text-[#71717a]">{t("test.needsAgent")}</p>
        </div>
      )}

      {running && view === "console" && (
        <div className="flex min-h-0 flex-1 flex-col">
          <div className="flex items-center gap-4 border-b border-[#27272a] px-4 py-3">
            <Bars level={anyLevel} className={aiTalking ? "text-[#60a5fa]" : "text-[#4ade80]"} />
            <span className={clsx("text-[13px]", aiTalking ? "text-[#60a5fa]" : "text-[#a1a1aa]")}>{status}</span>
            {noise && (
              <span
                className={clsx(
                  "ml-auto shrink-0 rounded border px-1.5 py-0.5 text-[11px] font-semibold",
                  noise.on ? "border-[#16a34a] text-[#4ade80]" : "border-[#3f3f46] text-[#a1a1aa]",
                )}
                title={t("noise.live.title", { mode: t(`noise.mode.${noise.mode}` as TKey) })}
              >
                {noise.on ? t("noise.live.on") : t("noise.live.off")}
                {noise.on && noise.krisp ? ` · ${t("noise.live.krisp")}` : ""} · {t("noise.live.bg", { db: noise.db })}
              </span>
            )}
          </div>
          <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto px-3 py-3 sm:px-6">
            {lines.length === 0 && !said && <p className="py-2 text-[#52525b]">{t("test.consoleEmpty")}</p>}
            {lines.map((l) => (
              <ConsoleLine key={l.id} line={l} />
            ))}
            {said && <ConsoleLine line={{ id: 0, who: "client", text: said }} />}
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-[#27272a] px-4 py-3 font-sans text-[12px] text-[#71717a]">
            <span className="flex flex-wrap gap-x-4 gap-y-1">
              <span><span className="text-[#4ade80]">■</span> {t("test.legend.related")}</span>
              <span><span className="text-[#fbbf24]">■</span> {t("test.legend.ignored")}</span>
              <span><span className="text-[#60a5fa]">■</span> {t("test.legend.number")}</span>
            </span>
            <button onClick={() => void stop()} className="flex shrink-0 items-center gap-2 rounded-full bg-[#dc2626] px-4 py-2 text-sm font-bold text-white">
              <PhoneOff size={16} /> {t("test.end")}
            </button>
          </div>
        </div>
      )}

      {running && view === "simple" && (
        <div className="flex flex-1 flex-col items-center justify-center gap-8 font-sans">
          <Orb level={anyLevel} aiTalking={aiTalking} />
          <p className={clsx("text-sm", aiTalking ? "text-[#60a5fa]" : "text-[#a1a1aa]")}>{status}</p>
          <button onClick={() => void stop()} className="grid h-16 w-16 place-items-center rounded-full bg-[#dc2626] text-white" aria-label={t("test.end")} title={t("test.end")}>
            <PhoneOff size={24} />
          </button>
        </div>
      )}

      {running && needsSound && (
        <button
          onClick={() => void roomRef.current?.startAudio().then(() => setNeedsSound(false))}
          className="fixed bottom-24 left-1/2 flex -translate-x-1/2 items-center gap-2 rounded-full bg-white px-5 py-3 font-sans text-sm font-bold text-black shadow-lg"
        >
          <Volume2 size={16} /> {t("test.tapForSound")}
        </button>
      )}
      {phase === "connecting" && (
        <div className="pointer-events-none fixed inset-x-0 bottom-6 flex justify-center font-sans text-[12px] text-[#71717a]">
          <Mic size={14} className="mr-1.5" /> {t("test.allowMic")}
        </div>
      )}
    </div>
  );
}
