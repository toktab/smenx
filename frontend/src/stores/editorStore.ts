import { create } from "zustand";
import { api, ApiError, type Word, type WordId, type WordOp } from "../api/client";
import { applyLocal, applyMany } from "../lib/timing";

export type SaveState = "saved" | "saving" | "error" | "offline";

interface UndoEntry {
  undo: WordOp[];
  redo: WordOp[];
}

interface EditorState {
  tid: number | null;
  words: Word[];
  selection: { anchor: WordId; focus: WordId } | null;
  editingId: WordId | null;
  mergeIds: WordId[] | null;
  undoStack: UndoEntry[];
  redoStack: UndoEntry[];
  pendingOps: WordOp[];
  inFlight: boolean;
  saveState: SaveState;
  lastError: string | null;
  flashIds: Set<WordId>;
  idMap: Record<string, number>; // client temp id -> server id
  load: (tid: number, words: Word[]) => void;
  reset: () => void;
  apply: (op: WordOp) => boolean;
  undo: () => void;
  redo: () => void;
  select: (id: WordId | null, extend?: boolean) => void;
  startEdit: (id: WordId | null, mergeIds?: WordId[] | null) => void;
  flush: () => Promise<void>;
  hasUnsaved: () => boolean;
}

const MAX_UNDO = 100;
const DEBOUNCE_MS = 800;
let timer: ReturnType<typeof setTimeout> | null = null;
let retryTimer: ReturnType<typeof setTimeout> | null = null;

export const useEditor = create<EditorState>((set, get) => {
  const schedule = () => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => void get().flush(), DEBOUNCE_MS);
  };

  const enqueue = (ops: WordOp[], touched: WordId[]) => {
    set((s) => ({ pendingOps: [...s.pendingOps, ...ops], saveState: "saving", flashIds: s.flashIds }));
    void touched;
    schedule();
  };

  return {
    tid: null,
    words: [],
    selection: null,
    editingId: null,
    mergeIds: null,
    undoStack: [],
    redoStack: [],
    pendingOps: [],
    inFlight: false,
    saveState: "saved",
    lastError: null,
    flashIds: new Set(),
    idMap: {},

    load: (tid, words) => {
      if (timer) clearTimeout(timer);
      set({
        tid,
        words,
        selection: null,
        editingId: null,
    mergeIds: null,
        undoStack: [],
        redoStack: [],
        pendingOps: [],
        inFlight: false,
        saveState: "saved",
        lastError: null,
        flashIds: new Set(),
        idMap: {},
      });
    },

    reset: () => get().load(-1, []),

    apply: (op) => {
      const r = applyLocal(get().words, op);
      if (!r) return false;
      set((s) => ({
        words: r.words,
        undoStack: [...s.undoStack, { undo: r.undo, redo: r.redo }].slice(-MAX_UNDO),
        redoStack: [],
      }));
      enqueue([r.sent], r.touched);
      return true;
    },

    undo: () => {
      const s = get();
      const entry = s.undoStack[s.undoStack.length - 1];
      if (!entry) return;
      const { words, applied } = applyMany(s.words, entry.undo);
      set({ words, undoStack: s.undoStack.slice(0, -1), redoStack: [...s.redoStack, entry], editingId: null });
      if (applied.length) enqueue(applied, []);
    },

    redo: () => {
      const s = get();
      const entry = s.redoStack[s.redoStack.length - 1];
      if (!entry) return;
      const { words, applied } = applyMany(s.words, entry.redo);
      set({ words, redoStack: s.redoStack.slice(0, -1), undoStack: [...s.undoStack, entry], editingId: null });
      if (applied.length) enqueue(applied, []);
    },

    select: (id, extend) => {
      if (id == null) return set({ selection: null });
      const sel = get().selection;
      if (extend && sel) set({ selection: { anchor: sel.anchor, focus: id } });
      else set({ selection: { anchor: id, focus: id } });
    },

    startEdit: (id, mergeIds = null) => set({ editingId: id, mergeIds: id == null ? null : mergeIds }),

    flush: async () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      const s = get();
      if (s.inFlight || !s.pendingOps.length || s.tid == null || s.tid < 0) return;
      const tid = s.tid;
      const batch = s.pendingOps;
      const map = s.idMap;
      const res = (id: WordId | null): WordId | null => (typeof id === "string" && map[id] != null ? map[id] : id);
      const resolved = batch.map((op) => {
        const o: any = { ...op };
        if ("word_id" in o) o.word_id = res(o.word_id);
        if ("after_word_id" in o) o.after_word_id = res(o.after_word_id);
        if ("word_ids" in o) o.word_ids = o.word_ids.map(res);
        return o;
      });
      set({ inFlight: true, pendingOps: [], saveState: "saving" });
      try {
        const out = await api<{ words: Word[]; id_map: Record<string, number> }>(`/transcripts/${tid}/words`, {
          method: "PATCH",
          json: { operations: resolved },
        });
        if (get().tid !== tid) return;
        const idMap = { ...get().idMap, ...out.id_map };
        const reverse: Record<number, string> = {};
        for (const [k, v] of Object.entries(idMap)) reverse[v] = k;
        const pendingTouch = new Set<WordId>();
        for (const op of get().pendingOps) {
          const o: any = op;
          if (o.word_id != null) pendingTouch.add(o.word_id);
          (o.word_ids ?? []).forEach((x: WordId) => pendingTouch.add(x));
        }
        const byLocal = new Map<WordId, Word>();
        for (const w of out.words) byLocal.set(reverse[w.id as number] ?? w.id, w);
        const flash = new Set<WordId>();
        const words = get().words.map((w) => {
          const sw = byLocal.get(w.id);
          if (!sw) return w;
          if (!sw.is_deleted) flash.add(w.id);
          if (pendingTouch.has(w.id)) return { ...w, position: sw.position };
          // keep the local id (temp ids stay stable in undo stacks), take server values
          return { ...sw, id: w.id };
        });
        set({ words, idMap, inFlight: false, saveState: get().pendingOps.length ? "saving" : "saved", lastError: null, flashIds: flash });
        setTimeout(() => {
          if (get().flashIds === flash) set({ flashIds: new Set() });
        }, 900);
        if (get().pendingOps.length) schedule();
      } catch (e) {
        const err = e as ApiError;
        // put the batch back in front and retry later
        set((st) => ({ pendingOps: [...batch, ...st.pendingOps], inFlight: false }));
        if (err.code === "bad_operation") {
          // server rejected the batch: drop it so we don't loop forever
          set((st) => ({ pendingOps: st.pendingOps.slice(batch.length), saveState: "error", lastError: err.message }));
          return;
        }
        set({ saveState: err.status === 0 ? "offline" : "error", lastError: err.message });
        if (retryTimer) clearTimeout(retryTimer);
        retryTimer = setTimeout(() => void get().flush(), 3000);
      }
    },

    hasUnsaved: () => get().pendingOps.length > 0 || get().inFlight,
  };
});

/** Ordered list of word ids in the current selection (visible words only). */
export function selectedRange(words: Word[], sel: EditorState["selection"]): number[] {
  if (!sel) return [];
  const a = words.findIndex((w) => w.id === sel.anchor);
  const b = words.findIndex((w) => w.id === sel.focus);
  if (a < 0 || b < 0) return [];
  const [lo, hi] = a <= b ? [a, b] : [b, a];
  const out: number[] = [];
  for (let i = lo; i <= hi; i++) if (!words[i].is_deleted) out.push(i);
  return out;
}
