import { AnimatePresence, motion } from "framer-motion";
import { ArrowDownToLine, Pencil, Play, Plus, RotateCcw, Trash2 } from "lucide-react";
import { forwardRef, memo, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { Virtuoso, type VirtuosoHandle } from "react-virtuoso";
import { create } from "zustand";
import clsx from "clsx";
import type { Speaker, Word, WordId } from "../../api/client";
import { useT } from "../../i18n";
import { buildParagraphs, paraOf, type Paragraph } from "../../lib/timing";
import { selectedRange, useEditor } from "../../stores/editorStore";
import { usePlayer } from "../../stores/playerStore";
import { useVerify } from "../../stores/verifyStore";
import { useSettings } from "../../stores/settingsStore";
import { SpeakerChip } from "./SpeakerChip";
import { FlagPopover } from "./VerifyPanel";
import { WordEditor } from "./WordEditor";
import { WordToken, type PlayState } from "./WordToken";

// ------------------------------------------------------------------ search state

interface SearchState {
  open: boolean;
  query: string;
  hits: number[]; // word indexes (first word of each match)
  hitSet: Set<number>; // every word index that is part of a match
  cursor: number;
  set: (p: Partial<SearchState>) => void;
}
export const useSearch = create<SearchState>((set) => ({
  open: false,
  query: "",
  hits: [],
  hitSet: new Set(),
  cursor: -1,
  set: (p) => set(p),
}));

export function runSearch(words: Word[], query: string) {
  const tokens = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hits: number[] = [];
  const hitSet = new Set<number>();
  if (tokens.length) {
    const vis: number[] = [];
    words.forEach((w, i) => !w.is_deleted && vis.push(i));
    for (let k = 0; k + tokens.length <= vis.length; k++) {
      let ok = true;
      for (let j = 0; j < tokens.length && ok; j++) {
        const txt = words[vis[k + j]].text.toLowerCase();
        ok = tokens.length === 1 ? txt.includes(tokens[0]) : j === 0 ? txt.endsWith(tokens[j]) : j === tokens.length - 1 ? txt.startsWith(tokens[j]) : txt === tokens[j];
      }
      if (ok) {
        hits.push(vis[k]);
        for (let j = 0; j < tokens.length; j++) hitSet.add(vis[k + j]);
      }
    }
  }
  return { hits, hitSet };
}

// ------------------------------------------------------------------ edit helpers

const nextVisible = (words: Word[], from: number, dir = 1) => {
  for (let i = from + dir; i >= 0 && i < words.length; i += dir) if (!words[i].is_deleted) return i;
  return -1;
};

export function beginEdit(id: WordId, mergeIds: WordId[] | null = null) {
  const s = useSettings.getState();
  if (s.pause_while_editing) usePlayer.getState().audio?.pause();
  useEditor.getState().select(id);
  useEditor.getState().startEdit(id, mergeIds);
}

function commitEdit(text: string, next: boolean) {
  const ed = useEditor.getState();
  const id = ed.editingId;
  if (id == null) return;
  const idxBefore = ed.words.findIndex((w) => w.id === id);
  const lastIdx = ed.mergeIds ? Math.max(...ed.mergeIds.map((m) => ed.words.findIndex((w) => w.id === m))) : idxBefore;
  const nextIdx = nextVisible(ed.words, lastIdx);
  const nextId = nextIdx >= 0 ? ed.words[nextIdx].id : null;
  if (ed.mergeIds && ed.mergeIds.length > 1) ed.apply({ op: "merge", word_ids: ed.mergeIds, text });
  else ed.apply({ op: "replace", word_id: id, text });
  ed.startEdit(null);
  if (next && nextId != null) beginEdit(nextId);
}

// ------------------------------------------------------------------ paragraph

interface ParaProps {
  para: Paragraph;
  paraIndex: number;
  words: Word[];
  speaker: Speaker | undefined;
  recordingId: string;
  tid: number;
}

const ParagraphView = memo(function ParagraphView({ para, words, speaker, recordingId, tid }: ParaProps) {
  // Only re-render this paragraph when the active word enters/leaves/moves within it
  const play = usePlayer((s) => {
    if (s.activeIndex < 0) return "none";
    if (s.activeIndex >= para.end) return "before";
    if (s.activeIndex < para.start) return "after";
    return `${s.activeIndex}:${s.lingering ? 1 : 0}`;
  });
  const editingId = useEditor((s) => s.editingId);
  const mergeIds = useEditor((s) => s.mergeIds);
  const flashIds = useEditor((s) => s.flashIds);
  const selection = useEditor((s) => s.selection);
  const showUncertain = useSettings((s) => s.show_uncertain);
  const showOriginal = useSettings((s) => s.show_original);
  const threshold = useSettings((s) => s.uncertain_threshold);
  const hitSet = useSearch((s) => s.hitSet);
  const flags = useVerify((s) => s.byWord);
  const okIds = useVerify((s) => s.okIds);

  const selected = useMemo(() => new Set(selectedRange(words, selection)), [words, selection]);
  const [activeIdx, lingering] = play.includes(":") ? [Number(play.split(":")[0]), play.endsWith(":1")] : [-1, false];

  const out: React.ReactNode[] = [];
  const mergeSet = mergeIds ? new Set(mergeIds) : null;
  for (let i = para.start; i < para.end; i++) {
    const w = words[i];
    if (w.is_deleted && !showOriginal) continue;
    if (mergeSet && mergeSet.has(w.id) && w.id !== editingId) continue; // merged words collapse into the editor
    if (out.length) out.push(" ");
    if (w.id === editingId) {
      const mergeWords = mergeIds ? words.filter((x) => mergeSet!.has(x.id)) : null;
      out.push(
        <WordEditor
          key={`ed-${String(w.id)}`}
          word={w}
          initial={mergeWords ? mergeWords.map((x) => x.text).join("") : w.text}
          rangeEnd={mergeWords ? (mergeWords[mergeWords.length - 1].end_ms ?? null) : null}
          onSave={commitEdit}
          onCancel={() => useEditor.getState().startEdit(null)}
        />,
      );
      continue;
    }
    let state: PlayState = "none";
    if (play === "before") state = "spoken";
    else if (play === "after") state = "upcoming";
    else if (activeIdx >= 0) state = i < activeIdx ? "spoken" : i === activeIdx ? (lingering ? "lingering" : "current") : "upcoming";
    out.push(
      <WordToken
        key={String(w.id)}
        word={w}
        index={i}
        play={state}
        selected={selected.has(i)}
        flash={flashIds.has(w.id)}
        uncertain={showUncertain && w.logprob != null && w.logprob < threshold}
        showOriginal={showOriginal}
        searchHit={hitSet.has(i)}
        flag={okIds.has(w.id) ? "ok" : (flags.get(w.id)?.level ?? null)}
      />,
    );
  }
  if (!out.length) return <div className="h-px" />;
  return (
    <div className="mx-auto max-w-[900px] px-5 pb-7 sm:px-2">
      {para.showSpeaker && speaker && <SpeakerChip speaker={speaker} recordingId={recordingId} tid={tid} />}
      <p className="m-0">{out}</p>
    </div>
  );
});

// ------------------------------------------------------------------ context menu

interface Ctx {
  x: number;
  y: number;
  index: number;
  inserting: "before" | "after" | null;
}

function ContextMenu({ ctx, onClose }: { ctx: Ctx; onClose: () => void }) {
  const t = useT();
  const words = useEditor((s) => s.words);
  const selection = useEditor((s) => s.selection);
  const [mode, setMode] = useState<Ctx["inserting"]>(ctx.inserting);
  const [text, setText] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const w = words[ctx.index];
  const sel = selectedRange(words, selection);

  useEffect(() => {
    const down = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", down);
      document.removeEventListener("keydown", key);
    };
  }, [onClose]);
  if (!w) return null;

  const doInsert = () => {
    const v = text.trim();
    if (!v) return onClose();
    const ed = useEditor.getState();
    let after: WordId | null = w.id;
    if (mode === "before") {
      const p = nextVisible(ed.words, ctx.index, -1);
      after = p >= 0 ? ed.words[p].id : null;
    }
    for (const part of v.split(/\s+/)) {
      const op = { op: "insert" as const, after_word_id: after, text: part };
      ed.apply(op);
      after = (op as any).client_id ?? after;
    }
    onClose();
  };

  const left = Math.min(ctx.x, window.innerWidth - 240);
  const top = Math.min(ctx.y, window.innerHeight - 260);
  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, scale: 0.98 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.12 }}
      className="menu fixed w-[230px]"
      style={{ left, top }}
      role="menu"
    >
      {mode ? (
        <div className="p-1">
          <input
            autoFocus
            className="input h-9 w-full"
            placeholder={mode === "after" ? t("tr.insertAfter") : t("tr.insertBefore")}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              e.stopPropagation();
              if (e.key === "Enter") doInsert();
              if (e.key === "Escape") onClose();
            }}
          />
        </div>
      ) : (
        <>
          {!w.is_deleted && (
            <button
              className="menu-item"
              onClick={() => {
                onClose();
                beginEdit(w.id);
              }}
            >
              <Pencil size={15} /> {t("tr.edit")}
            </button>
          )}
          <button
            className="menu-item"
            onClick={() => {
              onClose();
              if (w.start_ms != null) usePlayer.getState().playRange(w.start_ms, w.end_ms ?? w.start_ms);
            }}
          >
            <Play size={15} /> {t("tr.playWord")}
          </button>
          {sel.length > 1 && sel.includes(ctx.index) && (
            <button
              className="menu-item"
              onClick={() => {
                onClose();
                beginEdit(words[sel[0]].id, sel.map((i) => words[i].id));
              }}
            >
              <ArrowDownToLine size={15} /> {t("tr.merge")} ({sel.length})
            </button>
          )}
          <button className="menu-item" onClick={() => setMode("before")}>
            <Plus size={15} /> {t("tr.insertBefore")}
          </button>
          <button className="menu-item" onClick={() => setMode("after")}>
            <Plus size={15} /> {t("tr.insertAfter")}
          </button>
          {w.is_deleted ? (
            <button
              className="menu-item"
              onClick={() => {
                useEditor.getState().apply({ op: "restore", word_id: w.id });
                onClose();
              }}
            >
              <RotateCcw size={15} /> {t("tr.restore")}
            </button>
          ) : (
            <button
              className="menu-item text-danger"
              onClick={() => {
                const ed = useEditor.getState();
                const ids = sel.length > 1 && sel.includes(ctx.index) ? sel.map((i) => words[i].id) : [w.id];
                ids.forEach((id) => ed.apply({ op: "delete", word_id: id }));
                ed.select(null);
                onClose();
              }}
            >
              <Trash2 size={15} /> {t("tr.delete")}
            </button>
          )}
        </>
      )}
    </motion.div>
  );
}

// ------------------------------------------------------------------ main view

const VIRTUOSO_COMPONENTS = { Header: () => <div className="h-8" />, Footer: () => <div className="h-[40vh]" /> };

export interface TranscriptViewHandle {
  scrollToWord: (index: number) => void;
}

export const TranscriptView = forwardRef<TranscriptViewHandle, { speakers: Speaker[]; recordingId: string; tid: number }>(function TranscriptView(
  { speakers, recordingId, tid },
  ref,
) {
  const t = useT();
  const words = useEditor((s) => s.words);
  const autoScroll = usePlayer((s) => s.autoScroll);
  const hasActive = usePlayer((s) => s.activeIndex >= 0);
  const verifyOn = useVerify((s) => s.active);
  const showUncertain = useSettings((s) => s.show_uncertain);
  const virtuoso = useRef<VirtuosoHandle>(null);
  const scroller = useRef<HTMLElement | null>(null);
  const [ctx, setCtx] = useState<Ctx | null>(null);

  const speakerMap = useMemo(() => new Map(speakers.map((s) => [s.id, s])), [speakers]);
  const paras = useMemo(() => buildParagraphs(words, speakers.length > 0), [words, speakers.length]);
  const parasRef = useRef(paras);
  parasRef.current = paras;

  /** Bring a word to ~35% from the top of the transcript panel. */
  const scrollToWord = useCallback((index: number, onlyIfOutside = false) => {
    const sc = scroller.current;
    if (!sc || index < 0) return;
    const el = sc.querySelector<HTMLElement>(`[data-idx="${index}"]`);
    if (el) {
      const r = el.getBoundingClientRect();
      const s = sc.getBoundingClientRect();
      const rel = (r.top - s.top) / s.height;
      if (onlyIfOutside && rel > 0.15 && rel < 0.6) return;
      sc.scrollTo({ top: sc.scrollTop + (r.top - s.top) - s.height * 0.35, behavior: "smooth" });
    } else {
      const p = paraOf(parasRef.current, index);
      if (p >= 0) {
        virtuoso.current?.scrollToIndex({ index: p, align: "center" });
        // fine-tune once the paragraph is rendered
        setTimeout(() => {
          const el2 = sc.querySelector<HTMLElement>(`[data-idx="${index}"]`);
          if (el2) {
            const r = el2.getBoundingClientRect();
            const s = sc.getBoundingClientRect();
            sc.scrollTo({ top: sc.scrollTop + (r.top - s.top) - s.height * 0.35, behavior: "smooth" });
          }
        }, 60);
      }
    }
  }, []);

  useImperativeHandle(ref, () => ({ scrollToWord: (i) => scrollToWord(i) }), [scrollToWord]);

  // auto-scroll follows the active word
  useEffect(
    () =>
      usePlayer.subscribe((s, prev) => {
        if (s.activeIndex !== prev.activeIndex && s.autoScroll && s.activeIndex >= 0) scrollToWord(s.activeIndex, true);
        if (s.seekTick !== prev.seekTick && s.activeIndex >= 0) requestAnimationFrame(() => scrollToWord(usePlayer.getState().activeIndex, true));
      }),
    [scrollToWord],
  );

  // a manual scroll pauses auto-scroll
  const pauseAuto = useCallback(() => {
    if (usePlayer.getState().autoScroll) usePlayer.getState().setAutoScroll(false);
  }, []);
  const setScroller = useCallback(
    (el: HTMLElement | Window | null) => {
      const prev = scroller.current;
      if (prev) {
        prev.removeEventListener("wheel", pauseAuto);
        prev.removeEventListener("touchmove", pauseAuto);
      }
      scroller.current = el instanceof HTMLElement ? el : null;
      if (scroller.current) {
        scroller.current.addEventListener("wheel", pauseAuto, { passive: true });
        scroller.current.addEventListener("touchmove", pauseAuto, { passive: true });
        scroller.current.classList.add("scroll-thin");
      }
    },
    [pauseAuto],
  );

  const idxFromEvent = (e: React.MouseEvent) => {
    const el = (e.target as HTMLElement).closest<HTMLElement>("[data-idx]");
    return el ? Number(el.dataset.idx) : -1;
  };

  const onClick = (e: React.MouseEvent) => {
    const i = idxFromEvent(e);
    if (i < 0) return;
    const w = useEditor.getState().words[i];
    if (!w) return;
    useEditor.getState().select(w.id, e.shiftKey);
    if (e.shiftKey || w.is_deleted) return;
    if (e.detail > 1) return; // part of a double-click
    const vs = useVerify.getState();
    const f = vs.active ? vs.byWord.get(w.id) : undefined;
    if (f) {
      const r = (e.target as HTMLElement).closest<HTMLElement>("[data-idx]")!.getBoundingClientRect();
      vs.setOpen({ flag: f, x: r.left + r.width / 2, y: r.bottom });
      return;
    }
    // click = seek (keep playing if already playing, otherwise just move the highlight)
    const p = usePlayer.getState();
    if (w.start_ms != null) p.seek(w.start_ms, !!p.audio && !p.audio.paused);
  };
  const onDoubleClick = (e: React.MouseEvent) => {
    const i = idxFromEvent(e);
    const w = useEditor.getState().words[i];
    if (!w || w.is_deleted) return;
    e.preventDefault();
    window.getSelection()?.removeAllRanges();
    useVerify.getState().setOpen(null);
    beginEdit(w.id);
  };
  const onContextMenu = (e: React.MouseEvent) => {
    const i = idxFromEvent(e);
    if (i < 0) return;
    e.preventDefault();
    const w = useEditor.getState().words[i];
    const ed = useEditor.getState();
    if (!selectedRange(ed.words, ed.selection).includes(i)) ed.select(w.id);
    setCtx({ x: e.clientX, y: e.clientY, index: i, inserting: null });
  };

  return (
    <div
      className={clsx("transcript relative min-h-0 flex-1", showUncertain && "show-uncertain", verifyOn && "verify-on")}
      onClick={onClick}
      onDoubleClick={onDoubleClick}
      onContextMenu={onContextMenu}
      onMouseDown={(e) => e.shiftKey && e.preventDefault()}
      aria-label="Transcript"
    >
      <Virtuoso
        ref={virtuoso}
        scrollerRef={setScroller}
        style={{ height: "100%" }}
        data={paras}
        computeItemKey={(_, p) => p.key}
        increaseViewportBy={{ top: 600, bottom: 900 }}
        components={VIRTUOSO_COMPONENTS}
        itemContent={(i, p) => (
          <ParagraphView para={p} paraIndex={i} words={words} speaker={p.speakerId != null ? speakerMap.get(p.speakerId) : undefined} recordingId={recordingId} tid={tid} />
        )}
      />
      <AnimatePresence>
        {!autoScroll && hasActive && (
          <motion.button
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            className="btn btn-primary absolute bottom-6 left-1/2 -translate-x-1/2 rounded-full shadow-lg"
            onClick={(e) => {
              e.stopPropagation();
              usePlayer.getState().setAutoScroll(true);
              scrollToWord(usePlayer.getState().activeIndex);
            }}
          >
            <ArrowDownToLine size={16} /> {t("tr.backToCurrent")}
          </motion.button>
        )}
      </AnimatePresence>
      {ctx && <ContextMenu ctx={ctx} onClose={() => setCtx(null)} />}
      <FlagPopover tid={tid} />
    </div>
  );
});
