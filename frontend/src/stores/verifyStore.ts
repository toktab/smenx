import { create } from "zustand";
import type { Flag, WordId } from "../api/client";

interface VerifyState {
  active: boolean;
  /** open flags by word id */
  byWord: Map<WordId, Flag>;
  /** words that just got confirmed correct (green animation) */
  okIds: Set<WordId>;
  /** flag whose popover is open, with anchor position */
  open: { flag: Flag; x: number; y: number } | null;
  setActive: (v: boolean) => void;
  setFlags: (flags: Flag[]) => void;
  markOk: (wordId: WordId) => void;
  setOpen: (o: VerifyState["open"]) => void;
}

export const useVerify = create<VerifyState>((set, get) => ({
  active: false,
  byWord: new Map(),
  okIds: new Set(),
  open: null,
  setActive: (active) => set({ active, open: null }),
  setFlags: (flags) => set({ byWord: new Map(flags.filter((f) => f.status === "open").map((f) => [f.word_id, f])) }),
  markOk: (wordId) => {
    set({ okIds: new Set(get().okIds).add(wordId) });
    setTimeout(() => {
      const s = new Set(get().okIds);
      s.delete(wordId);
      set({ okIds: s });
    }, 1400);
  },
  setOpen: (open) => set({ open }),
}));
