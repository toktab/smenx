import { useEffect, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import { api } from "../../api/client";
import { useEditor } from "../../stores/editorStore";
import { usePlayer } from "../../stores/playerStore";
import { useSettings } from "../../stores/settingsStore";

const cssVar = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** wavesurfer.js v7 bound to the shared <audio> element; click/drag to seek; shows the current word region. */
export function Waveform({ audio, recordingId, durationMs }: { audio: HTMLAudioElement; recordingId: string; durationMs: number | null }) {
  const box = useRef<HTMLDivElement>(null);
  const region = useRef<HTMLDivElement>(null);
  const ws = useRef<WaveSurfer | null>(null);
  const theme = useSettings((s) => s.theme);
  const [peaks, setPeaks] = useState<{ peaks: number[]; duration: number } | null | undefined>(undefined);

  useEffect(() => {
    let alive = true;
    api<{ peaks: number[]; duration: number }>(`/recordings/${recordingId}/peaks`)
      .then((p) => alive && setPeaks(p))
      .catch(() => alive && setPeaks(null));
    return () => {
      alive = false;
    };
  }, [recordingId]);

  useEffect(() => {
    if (!box.current || peaks === undefined) return;
    const duration = peaks?.duration ?? (durationMs ? durationMs / 1000 : undefined);
    const w = WaveSurfer.create({
      container: box.current,
      media: audio,
      height: 48,
      waveColor: cssVar("--border"),
      progressColor: cssVar("--accent"),
      cursorColor: cssVar("--text"),
      cursorWidth: 2,
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      normalize: true,
      dragToSeek: true,
      ...(peaks ? { peaks: [peaks.peaks], duration } : {}),
    });
    w.on("interaction", () => usePlayer.setState((s) => ({ seekTick: s.seekTick + 1, autoScroll: true })));
    ws.current = w;
    return () => {
      ws.current = null;
      w.destroy(); // external media element is left alone by wavesurfer
    };
  }, [audio, peaks, durationMs]);

  useEffect(() => {
    ws.current?.setOptions({ waveColor: cssVar("--border"), progressColor: cssVar("--accent"), cursorColor: cssVar("--text") });
  }, [theme]);

  // current-word region overlay
  useEffect(() => {
    const total = () => (durationMs ? durationMs : (audio.duration || 0) * 1000);
    const place = (index: number) => {
      const el = region.current;
      const w = useEditor.getState().words[index];
      const dur = total();
      if (!el || !w || w.start_ms == null || !dur || !isFinite(dur)) {
        if (el) el.style.opacity = "0";
        return;
      }
      el.style.opacity = "1";
      el.style.left = `${(w.start_ms / dur) * 100}%`;
      el.style.width = `max(3px, ${(((w.end_ms ?? w.start_ms) - w.start_ms) / dur) * 100}%)`;
    };
    place(usePlayer.getState().activeIndex);
    return usePlayer.subscribe((s, prev) => s.activeIndex !== prev.activeIndex && place(s.activeIndex));
  }, [audio, durationMs]);

  return (
    <div className="relative min-w-0 flex-1">
      <div ref={region} className="pointer-events-none absolute inset-y-0 z-10 rounded-[3px] transition-all duration-100" style={{ background: "var(--accent-soft)", opacity: 0 }} />
      <div ref={box} className="relative" />
    </div>
  );
}
