import { motion } from "framer-motion";
import { Pause, Play, RotateCcw, RotateCw } from "lucide-react";
import { useEffect, useRef } from "react";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import { usePlayer } from "../../stores/playerStore";
import { useSettings } from "../../stores/settingsStore";
import { Waveform } from "./Waveform";

const RATES = [0.75, 1, 1.25, 1.5, 2];

/** Current time label updated straight from the media element (no React re-render per frame). */
function TimeLabel({ audio }: { audio: HTMLAudioElement }) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    let raf = 0;
    const loop = () => {
      if (ref.current) ref.current.textContent = formatTime(audio.currentTime * 1000);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [audio]);
  return <span ref={ref}>00:00</span>;
}

export function PlayerBar({ audio, recordingId, durationMs }: { audio: HTMLAudioElement; recordingId: string; durationMs: number | null }) {
  const t = useT();
  const { isPlaying, toggle, skip, playbackRate, setRate } = usePlayer();
  const saveRate = useSettings((s) => s.set);
  return (
    <div className="glass sticky bottom-0 z-30 border-t border-line">
      <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:gap-4 sm:px-6">
        <button className="btn btn-ghost btn-icon" onClick={() => skip(-5000)} aria-label={t("player.back5")} title={`${t("player.back5")} (←)`}>
          <RotateCcw size={18} />
        </button>
        <motion.button
          whileTap={{ scale: 0.94 }}
          className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-accent text-white shadow-lg"
          onClick={toggle}
          aria-label={isPlaying ? t("player.pause") : t("player.play")}
          title={`${isPlaying ? t("player.pause") : t("player.play")} (Space)`}
        >
          {isPlaying ? <Pause size={22} fill="currentColor" /> : <Play size={22} fill="currentColor" className="ml-0.5" />}
        </motion.button>
        <button className="btn btn-ghost btn-icon" onClick={() => skip(5000)} aria-label={t("player.fwd5")} title={`${t("player.fwd5")} (→)`}>
          <RotateCw size={18} />
        </button>
        <div className="tabular hidden w-[110px] shrink-0 text-sm text-muted sm:block">
          <TimeLabel audio={audio} /> / {formatTime(durationMs)}
        </div>
        <Waveform audio={audio} recordingId={recordingId} durationMs={durationMs} />
        <select
          className="input h-9 w-[78px] shrink-0 px-2 text-sm"
          value={playbackRate}
          aria-label={t("player.speed")}
          title={t("player.speed")}
          onChange={(e) => {
            setRate(+e.target.value);
            saveRate({ playback_rate: +e.target.value });
          }}
        >
          {RATES.map((r) => (
            <option key={r} value={r}>
              {r}×
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
