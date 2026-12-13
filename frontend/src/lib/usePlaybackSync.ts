import { useEffect, useMemo } from "react";
import { useEditor } from "../stores/editorStore";
import { usePlayer } from "../stores/playerStore";
import { activeAt, buildTimeline } from "./timing";

/**
 * requestAnimationFrame highlight loop (APP_SPEC section 6). Only touches the store when the
 * active word index changes, so React re-renders once per word, not once per frame.
 */
export function usePlaybackSync(audio: HTMLAudioElement | null) {
  const words = useEditor((s) => s.words);
  const timeline = useMemo(() => buildTimeline(words), [words]);

  useEffect(() => {
    if (!audio) return;
    const { setActive, setPlaying } = usePlayer.getState();
    let raf = 0;
    const compute = () => {
      const r = activeAt(timeline, audio.currentTime * 1000);
      setActive(r.index, r.lingering);
    };
    const loop = () => {
      compute();
      raf = requestAnimationFrame(loop);
    };
    const onPlay = () => {
      setPlaying(true);
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(loop);
    };
    const onPause = () => {
      setPlaying(false);
      cancelAnimationFrame(raf);
      compute();
    };
    audio.addEventListener("play", onPlay);
    audio.addEventListener("pause", onPause);
    audio.addEventListener("ended", onPause);
    audio.addEventListener("seeked", compute);
    if (!audio.paused) onPlay();
    else compute();
    return () => {
      cancelAnimationFrame(raf);
      audio.removeEventListener("play", onPlay);
      audio.removeEventListener("pause", onPause);
      audio.removeEventListener("ended", onPause);
      audio.removeEventListener("seeked", compute);
    };
  }, [audio, timeline]);
}
