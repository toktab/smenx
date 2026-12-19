import { create } from "zustand";
import { persist } from "zustand/middleware";

export type Theme = "dark" | "light";
export type Lang = "ka" | "en";

export interface SettingsState {
  theme: Theme;
  language: Lang;
  playback_rate: number;
  font_size: number;
  show_uncertain: boolean;
  show_original: boolean;
  pause_while_editing: boolean;
  uncertain_threshold: number;
  stt_model: string | null;
  ai_model: string | null;
  set: (patch: Partial<Omit<SettingsState, "set">>) => void;
}

export const SERVER_KEYS = [
  "theme",
  "language",
  "playback_rate",
  "font_size",
  "show_uncertain",
  "pause_while_editing",
  "uncertain_threshold",
  "stt_model",
  "ai_model",
] as const;

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      theme: "light",
      language: "ka",
      playback_rate: 1,
      font_size: 20,
      show_uncertain: true,
      show_original: false,
      pause_while_editing: true,
      uncertain_threshold: -1,
      stt_model: null,
      ai_model: null,
      set: (patch) => set(patch),
    }),
    { name: "kartuli-scribe-settings" },
  ),
);
