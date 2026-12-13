import { create } from "zustand";

interface PlayerState {
  audio: HTMLAudioElement | null;
  isPlaying: boolean;
  activeIndex: number; // index into the words array, -1 = none
  lingering: boolean; // in a pause after the active word
  playbackRate: number;
  autoScroll: boolean;
  durationMs: number;
  /** Bumped on every explicit seek so views can react (e.g. resume auto-scroll). */
  seekTick: number;
  setAudio: (a: HTMLAudioElement | null) => void;
  setActive: (index: number, lingering: boolean) => void;
  setPlaying: (p: boolean) => void;
  setRate: (r: number) => void;
  setAutoScroll: (v: boolean) => void;
  setDuration: (ms: number) => void;
  seek: (ms: number, play?: boolean) => void;
  toggle: () => void;
  skip: (deltaMs: number) => void;
  /** Play a range once (word preview). */
  playRange: (startMs: number, endMs: number) => void;
}

let rangeStopper: (() => void) | null = null;

export const usePlayer = create<PlayerState>((set, get) => ({
  audio: null,
  isPlaying: false,
  activeIndex: -1,
  lingering: false,
  playbackRate: 1,
  autoScroll: true,
  durationMs: 0,
  seekTick: 0,
  setAudio: (audio) => set({ audio }),
  setActive: (activeIndex, lingering) => {
    const s = get();
    if (s.activeIndex !== activeIndex || s.lingering !== lingering) set({ activeIndex, lingering });
  },
  setPlaying: (isPlaying) => set({ isPlaying }),
  setRate: (playbackRate) => {
    const a = get().audio;
    if (a) a.playbackRate = playbackRate;
    set({ playbackRate });
  },
  setAutoScroll: (autoScroll) => set({ autoScroll }),
  setDuration: (durationMs) => set({ durationMs }),
  seek: (ms, play) => {
    const a = get().audio;
    if (!a) return;
    a.currentTime = Math.max(0, ms / 1000 + 0.001);
    set((s) => ({ seekTick: s.seekTick + 1, autoScroll: true }));
    if (play) void a.play().catch(() => {});
  },
  toggle: () => {
    const a = get().audio;
    if (!a) return;
    rangeStopper?.();
    if (a.paused) void a.play().catch(() => {});
    else a.pause();
  },
  skip: (delta) => {
    const a = get().audio;
    if (!a) return;
    get().seek(a.currentTime * 1000 + delta, !a.paused);
  },
  playRange: (startMs, endMs) => {
    const a = get().audio;
    if (!a) return;
    rangeStopper?.();
    a.currentTime = startMs / 1000;
    const stopAt = Math.max(endMs, startMs + 150) / 1000;
    const onTime = () => {
      if (a.currentTime >= stopAt) {
        a.pause();
        cleanup();
      }
    };
    let raf = 0;
    const tick = () => {
      onTime();
      if (rangeStopper) raf = requestAnimationFrame(tick);
    };
    const cleanup = () => {
      cancelAnimationFrame(raf);
      rangeStopper = null;
    };
    rangeStopper = cleanup;
    void a.play().then(() => (raf = requestAnimationFrame(tick))).catch(cleanup);
  },
}));
