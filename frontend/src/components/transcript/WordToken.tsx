import { memo } from "react";
import clsx from "clsx";
import type { Word } from "../../api/client";
import { formatTime } from "../../lib/format";

export type PlayState = "none" | "spoken" | "current" | "lingering" | "upcoming";

interface Props {
  word: Word;
  index: number;
  play: PlayState;
  selected: boolean;
  flash: boolean;
  uncertain: boolean;
  showOriginal: boolean;
  searchHit: boolean;
  flag?: "yellow" | "red" | "ok" | null;
}

/** One word span. Events are delegated to the transcript container (data-idx). */
export const WordToken = memo(function WordToken({ word, index, play, selected, flash, uncertain, showOriginal, searchHit, flag }: Props) {
  const changed = showOriginal && word.original_text != null && word.original_text !== word.text && !word.is_deleted;
  return (
    <span
      data-idx={index}
      className={clsx(
        "w",
        play !== "none" && play !== "spoken" && play,
        selected && "selected",
        flash && "flash",
        uncertain && "uncertain",
        word.is_edited && "edited",
        word.is_deleted && "deleted",
        searchHit && "search-hit",
        flag && `flag-${flag}`,
      )}
      title={`${formatTime(word.start_ms, true)} – ${formatTime(word.end_ms, true)}${word.original_text && word.original_text !== word.text ? `\nAI: ${word.original_text}` : ""}`}
      aria-current={play === "current" ? "true" : undefined}
    >
      {changed && <span className="orig">{word.original_text}</span>}
      {word.text}
    </span>
  );
});
