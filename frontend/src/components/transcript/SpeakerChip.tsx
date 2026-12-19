import { useState } from "react";
import type { Speaker } from "../../api/client";
import { usePatchSpeaker } from "../../api/hooks";
import { toast } from "../ui/Toasts";

export function SpeakerChip({ speaker, recordingId, tid }: { speaker: Speaker; recordingId: string; tid: number }) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(speaker.display_name);
  const patch = usePatchSpeaker(recordingId, tid);
  const color = speaker.color ?? "var(--accent)";
  const save = () => {
    setEditing(false);
    const v = name.trim();
    if (v && v !== speaker.display_name) patch.mutate({ sid: speaker.id, display_name: v }, { onError: (e) => toast.error(e.message) });
    else setName(speaker.display_name);
  };
  if (editing)
    return (
      <input
        className="input mb-2 h-7 w-44 rounded-full px-3 text-[13px]"
        value={name}
        autoFocus
        maxLength={100}
        onChange={(e) => setName(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Enter") save();
          if (e.key === "Escape") {
            setName(speaker.display_name);
            setEditing(false);
          }
        }}
      />
    );
  return (
    <button
      className="mb-2 inline-flex h-7 items-center gap-2 rounded-full px-3 text-[13px] font-medium transition-colors"
      style={{ color, background: `color-mix(in srgb, ${color} 14%, transparent)` }}
      onClick={() => setEditing(true)}
      title="Rename"
    >
      <span className="h-2 w-2 rounded-full" style={{ background: color }} />
      {speaker.display_name}
    </button>
  );
}
