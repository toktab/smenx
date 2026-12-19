import { motion } from "framer-motion";
import { Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Word } from "../../api/client";
import { useT } from "../../i18n";
import { formatTime } from "../../lib/format";
import { usePlayer } from "../../stores/playerStore";

/**
 * Inline text box in the transcript font, with a small popover above it showing the word's
 * time range and a "play this word" button. Enter/Tab = save, Esc = cancel.
 */
export function WordEditor({
  word,
  initial,
  rangeEnd,
  onSave,
  onCancel,
}: {
  word: Word;
  initial: string;
  rangeEnd: number | null;
  onSave: (text: string, next: boolean) => void;
  onCancel: () => void;
}) {
  const t = useT();
  const [value, setValue] = useState(initial);
  const input = useRef<HTMLInputElement>(null);
  const done = useRef(false);
  const end = rangeEnd ?? word.end_ms;

  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);

  const finish = (save: boolean, next = false) => {
    if (done.current) return;
    done.current = true;
    if (save) onSave(value, next);
    else onCancel();
  };

  return (
    <span className="relative inline-block align-baseline">
      <motion.span
        initial={{ opacity: 0, y: 4 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.15 }}
        className="menu absolute bottom-full left-0 mb-2 flex min-w-0 items-center gap-2 whitespace-nowrap px-2 py-1.5 text-xs"
        style={{ lineHeight: 1.2 }}
        onMouseDown={(e) => e.preventDefault()}
      >
        <button
          className="btn btn-ghost h-7 px-2 text-xs"
          onClick={() => word.start_ms != null && usePlayer.getState().playRange(word.start_ms, end ?? word.start_ms)}
          title={t("tr.playWord")}
          aria-label={t("tr.playWord")}
        >
          <Play size={12} fill="currentColor" />
        </button>
        <span className="tabular text-muted">
          {formatTime(word.start_ms, true)} – {formatTime(end, true)}
        </span>
        <span className="text-muted">
          <span className="kbd">Enter</span> <span className="kbd">Esc</span>
        </span>
      </motion.span>
      <input
        ref={input}
        className="word-input"
        value={value}
        size={Math.max(value.length + 1, 3)}
        maxLength={255}
        aria-label={t("tr.edit")}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => finish(true)}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Enter") {
            e.preventDefault();
            finish(true);
          } else if (e.key === "Tab") {
            e.preventDefault();
            finish(true, !e.shiftKey);
          } else if (e.key === "Escape") {
            e.preventDefault();
            finish(false);
          }
        }}
      />
    </span>
  );
}
