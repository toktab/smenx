import clsx from "clsx";
import { AlertTriangle, Check, Ear, Hash, Pause, Pencil, Play, Undo2 } from "lucide-react";
import { useState } from "react";
import { useCheckNumber, type Call, type CallNumber } from "../../api/callHooks";
import { useT, type TKey } from "../../i18n";
import { formatPhone, formatTime } from "../../lib/format";
import type { CallPlayerState } from "./CallPlayer";
import { toast } from "../ui/Toasts";

// missing digits / unclear = red, too many = orange, right length = green
const statusTag: Record<CallNumber["status"], string> = {
  ok: "tag-green",
  incomplete: "tag-red",
  too_long: "tag-orange",
  unclear: "tag-red",
  check: "",
};

/**
 * The moments the caller said a phone number: play just that piece of the recording, see what the
 * AI heard, and confirm or type the right number. Saved even when the AI did not understand it.
 */
export function NumberMoments({ c, p }: { c: Call; p: CallPlayerState }) {
  const t = useT();
  const items = c.numbers ?? [];
  if (!items.length) return null;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5">
        <div className="lbl flex items-center gap-1.5">
          <Hash size={12} /> {t("calls.numbers.title")}
        </div>
        <span className="text-xs text-muted">{t("calls.numbers.hint")}</span>
      </div>
      <div className="overflow-hidden rounded-lg border border-line">
        {items.map((m) => (
          <NumberRow key={m.key} c={c} m={m} p={p} />
        ))}
      </div>
    </div>
  );
}

function NumberRow({ c, m, p }: { c: Call; m: CallNumber; p: CallPlayerState }) {
  const t = useT();
  const check = useCheckNumber();
  const [editing, setEditing] = useState(false);
  const ai = m.ai_check;
  const aiSure = !!ai && ai.agree >= 2; // two or more listens of the recording heard the same number
  // the check comes a few seconds after the call: it fills the box until the person types something
  const [typed, setValue] = useState<string | null>(null);
  const value = typed ?? m.verified ?? (aiSure ? formatPhone(ai.value) : m.heard);
  const playingThis = p.snippet === m.key && p.playing;
  const vars = { digits: m.digits, expected: m.expected ?? "?" };

  const save = (verified: string | null) =>
    check.mutate(
      { id: c.id, key: m.key, verified },
      {
        onSuccess: () => {
          setEditing(false);
          if (verified) toast.success(t("calls.numbers.saved"));
        },
        onError: (e) => toast.error(e.message),
      },
    );

  return (
    <div className={clsx("border-b border-[var(--row-line)] px-3 py-2.5 last:border-b-0", m.verified && "bg-[var(--green-soft)]")}>
      <div className="flex flex-wrap items-center gap-3">
        <button
          className="btn btn-icon h-8 w-8"
          disabled={!p.hasAudio}
          onClick={() => p.playRange(m.key, m.start, m.end)}
          aria-label={playingThis ? t("calls.numbers.stop") : t("calls.numbers.play")}
          title={playingThis ? t("calls.numbers.stop") : t("calls.numbers.play")}
        >
          {playingThis ? <Pause size={16} /> : <Play size={16} />}
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="tabular text-xs text-muted" title={m.timing !== "words" ? t("calls.numbers.approx") : undefined}>
              {m.timing !== "words" && "≈ "}
              {formatTime(m.start * 1000)}–{formatTime(m.end * 1000)}
            </span>
            {m.verified ? (
              <span className="ph ph-ok text-[15px]">{m.verified}</span>
            ) : (
              <span className="text-sm">
                <span className="text-muted">{t("calls.numbers.heard")}: </span>
                {m.heard ? (
                  <span className={clsx("ph text-[15px]", (m.status === "incomplete" || m.status === "unclear") && "ph-missing")}>{m.heard}</span>
                ) : (
                  <span className="italic text-muted">{t("calls.numbers.notUnderstood")}</span>
                )}
              </span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
            {m.verified ? (
              <span className="tag tag-green">
                <Check size={12} /> {t("calls.numbers.verified")}
                {m.heard && m.heard !== m.verified && <span className="text-muted"> · {t("calls.numbers.heard")}: {m.heard}</span>}
              </span>
            ) : (
              <span className={clsx("tag", statusTag[m.status])}>
                {m.status !== "ok" && <AlertTriangle size={12} />} {t(`calls.numbers.status.${m.status}` as TKey, vars)}
              </span>
            )}
            {!m.verified && m.low_confidence && m.confidence != null && (
              <span className="tag tag-orange">
                {t("calls.numbers.unsure", { pct: Math.round(m.confidence * 100) })}
              </span>
            )}
            {!m.verified && ai && (
              <span className={clsx("tag", aiSure ? "tag-green" : "tag-orange")}>
                <Ear size={12} /> {t("calls.numbers.aiCheck", { number: formatPhone(ai.value), agree: ai.agree, listens: ai.listens })}
              </span>
            )}
            {m.heard_text && (
              <span className="truncate text-muted" title={`${t("calls.numbers.words")}: ${m.heard_text}`}>
                “{m.heard_text}”
              </span>
            )}
          </div>
        </div>
        {m.verified && !editing && (
          <div className="flex gap-1">
            <button className="btn btn-ghost h-8 text-sm" onClick={() => { setValue(m.verified ?? ""); setEditing(true); }}>
              <Pencil size={14} /> {t("calls.numbers.edit")}
            </button>
            <button className="btn btn-ghost btn-icon" disabled={check.isPending} onClick={() => save(null)} aria-label={t("calls.numbers.undo")} title={t("calls.numbers.undo")}>
              <Undo2 size={15} />
            </button>
          </div>
        )}
      </div>
      {(!m.verified || editing) && (
        <form
          className="mt-2 flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (value.trim()) save(value.trim());
          }}
        >
          <input
            className="input tabular h-9 min-w-48 flex-1 border-[var(--text)] font-semibold [font-family:var(--mono)]"
            inputMode="tel"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder={t("calls.numbers.placeholder")}
            aria-label={t("calls.numbers.placeholder")}
          />
          <button type="submit" className="btn btn-primary h-9" disabled={!value.trim() || check.isPending}>
            <Check size={15} /> {t("calls.numbers.confirm")}
          </button>
        </form>
      )}
    </div>
  );
}
