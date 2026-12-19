import { AlertCircle, ArrowDownToLine, Check, ChevronDown, ChevronUp, CloudOff, Eye, Loader2, Redo2, Search, SkipForward, Undo2, X } from "lucide-react";
import { useEffect, useRef } from "react";
import clsx from "clsx";
import { useT } from "../../i18n";
import { selectedRange, useEditor } from "../../stores/editorStore";
import { useSettings } from "../../stores/settingsStore";
import { beginEdit, runSearch, useSearch } from "./TranscriptView";

export function SaveIndicator() {
  const t = useT();
  const state = useEditor((s) => s.saveState);
  const err = useEditor((s) => s.lastError);
  const map = {
    saved: { icon: <Check size={14} />, text: t("tr.saved"), color: "var(--text-muted)" },
    saving: { icon: <Loader2 size={14} className="animate-spin" />, text: t("tr.saving"), color: "var(--text-muted)" },
    error: { icon: <AlertCircle size={14} />, text: err ? `${t("tr.saveError")}: ${err}` : t("tr.saveError"), color: "var(--danger)" },
    offline: { icon: <CloudOff size={14} />, text: t("tr.offline"), color: "var(--warning)" },
  }[state];
  return (
    <span className="flex items-center gap-1.5 text-xs" style={{ color: map.color }} role="status" aria-live="polite">
      {map.icon}
      <span className="hidden max-w-[260px] truncate md:inline">{map.text}</span>
    </span>
  );
}

/** Pill-shaped toggle used across the transcript toolbar. Fixed size, so nothing moves when it changes. */
export function Toggle({ on, onClick, label, short, icon }: { on: boolean; onClick: () => void; label: string; short?: string; icon: React.ReactNode }) {
  return (
    <button
      className={clsx("tb-btn", on && "tb-on")}
      onClick={onClick}
      aria-pressed={on}
      aria-label={label}
      title={label}
    >
      {icon}
      <span className="hidden whitespace-nowrap md:inline">{short ?? label}</span>
    </button>
  );
}

export function Sep() {
  return <span className="mx-0.5 h-5 w-px shrink-0 bg-border" aria-hidden />;
}

export function SearchBar({ onJump }: { onJump: (index: number) => void }) {
  const t = useT();
  const { open, query, hits, cursor, set } = useSearch();
  const words = useEditor((s) => s.words);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  useEffect(() => {
    const r = runSearch(words, query);
    set({ hits: r.hits, hitSet: r.hitSet, cursor: r.hits.length ? Math.min(Math.max(useSearch.getState().cursor, 0), r.hits.length - 1) : -1 });
  }, [words, query, set]);
  if (!open) return null;
  const go = (dir: 1 | -1) => {
    if (!hits.length) return;
    const c = (cursor + dir + hits.length) % hits.length;
    set({ cursor: c });
    onJump(hits[c]);
  };
  return (
    <div className="flex items-center gap-1">
      <input
        ref={input}
        className="input h-8 w-48 text-sm"
        placeholder={t("tr.search")}
        value={query}
        onChange={(e) => set({ query: e.target.value, cursor: 0 })}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Enter") go(e.shiftKey ? -1 : 1);
          if (e.key === "Escape") set({ open: false, query: "" });
        }}
        aria-label={t("tr.search")}
      />
      <span className="tabular w-14 text-center text-xs text-muted">{query ? `${hits.length ? cursor + 1 : 0}/${hits.length}` : ""}</span>
      <button className="btn btn-ghost btn-icon h-8 w-8" onClick={() => go(-1)} aria-label="Previous">
        <ChevronUp size={15} />
      </button>
      <button className="btn btn-ghost btn-icon h-8 w-8" onClick={() => go(1)} aria-label="Next">
        <ChevronDown size={15} />
      </button>
      <button className="btn btn-ghost btn-icon h-8 w-8" onClick={() => set({ open: false, query: "" })} aria-label="Close">
        <X size={15} />
      </button>
    </div>
  );
}

export function Toolbar({ onNextUncertain, onJump }: { onNextUncertain: () => void; onJump: (i: number) => void }) {
  const t = useT();
  const s = useSettings();
  const canUndo = useEditor((e) => e.undoStack.length > 0);
  const canRedo = useEditor((e) => e.redoStack.length > 0);
  const words = useEditor((e) => e.words);
  const selection = useEditor((e) => e.selection);
  const sel = selectedRange(words, selection);
  const searchOpen = useSearch((x) => x.open);
  return (
    <div className="flex shrink-0 items-center gap-1">
      <div className="tb-group">
        <Toggle
          on={s.show_uncertain}
          onClick={() => s.set({ show_uncertain: !s.show_uncertain })}
          label={t("tr.uncertain")}
          short={t("tr.uncertainShort")}
          icon={<span className="text-[13px] font-semibold underline decoration-dotted decoration-2 underline-offset-4" style={{ textDecorationColor: "var(--warning)" }}>ა</span>}
        />
        <button className="tb-btn tb-icon" disabled={!s.show_uncertain} onClick={onNextUncertain} title={`${t("tr.nextUncertain")} (N)`} aria-label={t("tr.nextUncertain")}>
          <SkipForward size={15} />
        </button>
        <Toggle on={s.show_original} onClick={() => s.set({ show_original: !s.show_original })} label={t("tr.original")} short={t("tr.originalShort")} icon={<Eye size={15} />} />
      </div>
      <Sep />
      <button className="tb-btn tb-icon" disabled={!canUndo} onClick={() => useEditor.getState().undo()} title={`${t("tr.undo")} (Ctrl+Z)`} aria-label={t("tr.undo")}>
        <Undo2 size={16} />
      </button>
      <button className="tb-btn tb-icon" disabled={!canRedo} onClick={() => useEditor.getState().redo()} title={`${t("tr.redo")} (Ctrl+Y)`} aria-label={t("tr.redo")}>
        <Redo2 size={16} />
      </button>
      {sel.length > 1 && (
        <button className="tb-btn tb-on" onClick={() => beginEdit(words[sel[0]].id, sel.map((i) => words[i].id))} title={t("tr.selectedN", { n: sel.length })}>
          <ArrowDownToLine size={15} /> {t("tr.merge")} ({sel.length})
        </button>
      )}
      <Sep />
      {searchOpen ? (
        <SearchBar onJump={onJump} />
      ) : (
        <button className="tb-btn tb-icon" onClick={() => useSearch.getState().set({ open: true })} title={`${t("tr.search")} (Ctrl+F)`} aria-label={t("tr.search")}>
          <Search size={16} />
        </button>
      )}
      <label className="ml-1 hidden shrink-0 items-center gap-2 text-xs text-muted 2xl:flex" title={t("tr.fontSize")}>
        <span className="text-[11px]">A</span>
        <input type="range" min={16} max={28} value={s.font_size} onChange={(e) => s.set({ font_size: +e.target.value })} className="w-20" aria-label={t("tr.fontSize")} />
        <span className="text-[15px]">A</span>
      </label>
    </div>
  );
}
