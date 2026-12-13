import type { Word, WordId, WordOp } from "../api/client";

/** Index into `entries` of the last entry whose start <= t, or -1. Entries sorted by start. */
export function lastStartingBefore(starts: Float64Array | number[], t: number): number {
  let lo = 0;
  let hi = starts.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (starts[mid] <= t) {
      ans = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return ans;
}

export interface Timeline {
  starts: Float64Array;
  ends: Float64Array;
  idx: Int32Array; // index into words array
}

/** Visible, timed words sorted by start (spacing and deleted words skipped). */
export function buildTimeline(words: Word[]): Timeline {
  const items: { s: number; e: number; i: number }[] = [];
  words.forEach((w, i) => {
    if (w.is_deleted || w.type === "spacing" || w.start_ms == null) return;
    items.push({ s: w.start_ms, e: w.end_ms ?? w.start_ms, i });
  });
  items.sort((a, b) => a.s - b.s || a.i - b.i);
  return {
    starts: Float64Array.from(items.map((x) => x.s)),
    ends: Float64Array.from(items.map((x) => x.e)),
    idx: Int32Array.from(items.map((x) => x.i)),
  };
}

export const LINGER_GAP_MS = 300;

/** Active word index (into words) and whether we're in a pause after it. */
export function activeAt(tl: Timeline, t: number): { index: number; lingering: boolean } {
  const k = lastStartingBefore(tl.starts, t);
  if (k < 0) return { index: -1, lingering: false };
  const lingering = t > tl.ends[k] + LINGER_GAP_MS;
  return { index: tl.idx[k], lingering };
}

/** Split [start,end] proportionally to text length (mirror of the server rule). */
export function splitTiming(start: number | null, end: number | null, texts: string[]): [number | null, number | null][] {
  if (start == null || end == null) return texts.map(() => [start, end]);
  const total = texts.reduce((a, t) => a + Math.max(t.length, 1), 0);
  const span = Math.max(end - start, 0);
  const out: [number, number][] = [];
  let cursor = start;
  let acc = 0;
  texts.forEach((t, i) => {
    acc += Math.max(t.length, 1);
    // Python's round() is banker's rounding; match it for .5 cases
    const raw = (span * acc) / total;
    const e = i === texts.length - 1 ? end : start + roundHalfEven(raw);
    out.push([cursor, e]);
    cursor = e;
  });
  return out;
}

function roundHalfEven(x: number): number {
  const f = Math.floor(x);
  const d = x - f;
  if (Math.abs(d - 0.5) < 1e-9) return f % 2 === 0 ? f : f + 1;
  return Math.round(x);
}

export function insertTiming(prev: Word | null, next: Word | null): [number, number] {
  const pEnd = prev?.end_ms ?? null;
  const pStart = prev?.start_ms ?? null;
  const nStart = next?.start_ms ?? null;
  if (pEnd != null && nStart != null && nStart > pEnd) return [pEnd, nStart];
  if (pStart != null && pEnd != null) return [pStart + Math.floor((pEnd - pStart) / 2), pEnd];
  if (!prev && nStart != null) return [Math.max(nStart - 300, 0), nStart];
  if (pEnd != null) return [pEnd, pEnd + 300];
  return [0, 0];
}

export const cleanText = (t: string) => t.split(/\s+/).filter(Boolean).join(" ");

let tmpCounter = 0;
export const newTempId = () => `tmp-${Date.now().toString(36)}-${++tmpCounter}`;

export interface Applied {
  words: Word[];
  undo: WordOp[];
  redo: WordOp[];
  touched: WordId[];
  sent: WordOp; // the normalised op to send to the server
}

const visibleNeighbour = (words: Word[], from: number, dir: 1 | -1): Word | null => {
  for (let i = from; i >= 0 && i < words.length; i += dir) {
    const w = words[i];
    if (!w.is_deleted && w.type !== "spacing") return w;
  }
  return null;
};

/**
 * Apply one op locally (optimistic). Returns the new array, the ops to undo it, and concrete ops to redo it.
 * The same rules run on the server, which stays the source of truth.
 */
export function applyLocal(words: Word[], op: WordOp): Applied | null {
  const find = (id: WordId) => words.findIndex((w) => w.id === id);
  const next = words.slice();
  const snap = (w: Word) => ({ text: w.text, start: w.start_ms ?? 0, end: w.end_ms ?? 0 });

  switch (op.op) {
    case "replace": {
      const i = find(op.word_id);
      if (i < 0) return null;
      const text = cleanText(op.text);
      if (!text) return applyLocal(words, { op: "delete", word_id: op.word_id });
      if (text.includes(" ")) return applyLocal(words, { op: "split", word_id: op.word_id, texts: text.split(" ") });
      const w = words[i];
      if (w.text === text) return null;
      next[i] = { ...w, text, is_edited: w.original_text == null || text !== w.original_text };
      return { words: next, sent: op, undo: [{ op: "replace", word_id: w.id, text: w.text }], redo: [{ op: "replace", word_id: w.id, text }], touched: [w.id] };
    }
    case "split": {
      const i = find(op.word_id);
      if (i < 0) return null;
      const texts = op.texts.map(cleanText).filter(Boolean);
      if (texts.length < 2) return texts.length ? applyLocal(words, { op: "replace", word_id: op.word_id, text: texts[0] }) : null;
      const w = words[i];
      const old = snap(w);
      const timings = splitTiming(w.start_ms, w.end_ms, texts);
      const ids = op.client_ids && op.client_ids.length === texts.length - 1 ? op.client_ids : texts.slice(1).map(() => newTempId());
      op.client_ids = ids;
      next[i] = { ...w, text: texts[0], start_ms: timings[0][0], end_ms: timings[0][1], is_edited: true };
      const created: Word[] = texts.slice(1).map((t, k) => ({
        id: ids[k],
        position: 0,
        type: "word",
        text: t,
        original_text: null,
        start_ms: timings[k + 1][0],
        end_ms: timings[k + 1][1],
        speaker_id: w.speaker_id,
        logprob: null,
        is_edited: true,
        is_inserted: true,
        is_deleted: false,
      }));
      next.splice(i + 1, 0, ...created);
      return {
        words: next,
        sent: op,
        undo: [...ids.map((id) => ({ op: "delete" as const, word_id: id })), { op: "retime", word_id: w.id, start_ms: old.start, end_ms: old.end, text: old.text }],
        redo: [
          ...ids.map((id) => ({ op: "restore" as const, word_id: id })),
          { op: "retime", word_id: w.id, start_ms: timings[0][0] ?? 0, end_ms: timings[0][1] ?? 0, text: texts[0] },
        ],
        touched: [w.id, ...ids],
      };
    }
    case "merge": {
      const idxs = op.word_ids.map(find).filter((i) => i >= 0).sort((a, b) => a - b);
      if (idxs.length < 2) return null;
      const first = words[idxs[0]];
      const last = words[idxs[idxs.length - 1]];
      const text = cleanText(op.text).replace(/ /g, "");
      if (!text) return null;
      next[idxs[0]] = { ...first, text, end_ms: last.end_ms ?? first.end_ms, is_edited: true, is_deleted: false };
      const others = idxs.slice(1).map((i) => words[i]);
      for (const i of idxs.slice(1)) next[i] = { ...words[i], is_deleted: true };
      const o = snap(first);
      return {
        words: next,
        sent: op,
        undo: [
          ...others.filter((w) => !w.is_deleted).map((w) => ({ op: "restore" as const, word_id: w.id })),
          { op: "retime", word_id: first.id, start_ms: o.start, end_ms: o.end, text: o.text },
        ],
        redo: [{ op: "merge", word_ids: idxs.map((i) => words[i].id), text }],
        touched: idxs.map((i) => words[i].id),
      };
    }
    case "insert": {
      const text = cleanText(op.text).replace(/ /g, "");
      if (!text) return null;
      const i = op.after_word_id == null ? -1 : find(op.after_word_id);
      if (op.after_word_id != null && i < 0) return null;
      const prev = i >= 0 ? visibleNeighbour(words, i, -1) : null;
      const nxt = visibleNeighbour(words, i + 1, 1);
      const [s, e] = op.start_ms != null && op.end_ms != null ? [op.start_ms, op.end_ms] : insertTiming(prev, nxt);
      const id = op.client_id ?? newTempId();
      op.client_id = id;
      op.text = text;
      const anchor = i >= 0 ? words[i] : nxt;
      next.splice(i + 1, 0, {
        id,
        position: 0,
        type: "word",
        text,
        original_text: null,
        start_ms: s,
        end_ms: e,
        speaker_id: anchor?.speaker_id ?? null,
        logprob: null,
        is_edited: true,
        is_inserted: true,
        is_deleted: false,
      });
      return { words: next, sent: op, undo: [{ op: "delete", word_id: id }], redo: [{ op: "restore", word_id: id }], touched: [id] };
    }
    case "delete":
    case "restore": {
      const i = find(op.word_id);
      if (i < 0) return null;
      const del = op.op === "delete";
      if (words[i].is_deleted === del) return null;
      next[i] = { ...words[i], is_deleted: del };
      return {
        words: next,
        sent: op,
        undo: [{ op: del ? "restore" : "delete", word_id: op.word_id }],
        redo: [{ op: op.op, word_id: op.word_id }],
        touched: [op.word_id],
      };
    }
    case "retime": {
      const i = find(op.word_id);
      if (i < 0 || op.end_ms < op.start_ms || op.start_ms < 0) return null;
      const w = words[i];
      const o = snap(w);
      const text = op.text != null && cleanText(op.text) ? cleanText(op.text) : w.text;
      next[i] = { ...w, start_ms: op.start_ms, end_ms: op.end_ms, text, is_edited: true };
      return {
        words: next,
        sent: op,
        undo: [{ op: "retime", word_id: w.id, start_ms: o.start, end_ms: o.end, text: o.text }],
        redo: [{ ...op }],
        touched: [w.id],
      };
    }
  }
}

/** Apply several ops in sequence (used by undo/redo). */
export function applyMany(words: Word[], ops: WordOp[]): { words: Word[]; applied: WordOp[] } {
  let cur = words;
  const applied: WordOp[] = [];
  for (const op of ops) {
    const r = applyLocal(cur, op);
    if (r) {
      cur = r.words;
      applied.push(op);
    }
  }
  return { words: cur, applied };
}

export interface Paragraph {
  key: string;
  start: number; // index into words
  end: number; // exclusive
  speakerId: number | null;
  startMs: number | null;
  showSpeaker: boolean;
}

/** Group words into paragraphs by speaker change or a pause > 1.5 s (deleted words ride along). */
export function buildParagraphs(words: Word[], hasSpeakers: boolean, maxWords = 120): Paragraph[] {
  const paras: Paragraph[] = [];
  let curStart = 0;
  let lastVisible: Word | null = null;
  let count = 0;
  const push = (end: number) => {
    if (end <= curStart) return;
    const firstVis = words.slice(curStart, end).find((w) => !w.is_deleted) ?? words[curStart];
    const prev = paras[paras.length - 1];
    paras.push({
      key: String(words[curStart].id),
      start: curStart,
      end,
      speakerId: firstVis.speaker_id,
      startMs: firstVis.start_ms,
      showSpeaker: hasSpeakers && (!prev || prev.speakerId !== firstVis.speaker_id),
    });
    curStart = end;
    count = 0;
  };
  words.forEach((w, i) => {
    if (w.is_deleted || w.type === "spacing") return;
    if (lastVisible) {
      const pause = (w.start_ms ?? 0) - (lastVisible.end_ms ?? 0);
      if (w.speaker_id !== lastVisible.speaker_id || pause > 1500 || count >= maxWords) push(i);
    }
    lastVisible = w;
    count++;
  });
  push(words.length);
  return paras;
}

/** Paragraph index containing word index i (paragraphs are contiguous). */
export function paraOf(paras: Paragraph[], i: number): number {
  let lo = 0;
  let hi = paras.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (i < paras[mid].start) hi = mid - 1;
    else if (i >= paras[mid].end) lo = mid + 1;
    else return mid;
  }
  return -1;
}
