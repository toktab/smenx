import clsx from "clsx";
import { AudioLines } from "lucide-react";
import { type NoiseMode, useNoiseSetting, useSaveNoiseSetting } from "../../api/answerHooks";
import { useT, type TKey } from "../../i18n";

const MODES: NoiseMode[] = ["off", "auto", "on"];

/**
 * Noise filter for what the phone agent hears (like Discord's noise suppression): off, auto, on.
 * Saved in SmenX; the agent reads it at the start of every call. `dark` is the Test page's look.
 */
export function NoiseFilterControl({ dark = false, compact = false }: { dark?: boolean; compact?: boolean }) {
  const t = useT();
  const q = useNoiseSetting();
  const save = useSaveNoiseSetting();
  const value = q.data ?? { mode: "auto" as NoiseMode, krisp: true };

  const buttons = (
    <span
      className={clsx("inline-flex overflow-hidden rounded-md border", dark ? "border-[#3f3f46]" : "border-[var(--border-strong)]")}
      role="radiogroup"
      aria-label={t("noise.title")}
    >
      {MODES.map((m) => {
        const on = value.mode === m;
        return (
          <button
            key={m}
            type="button"
            role="radio"
            aria-checked={on}
            disabled={q.isLoading}
            onClick={() => save.mutate({ ...value, mode: m })}
            className={clsx(
              "h-[30px] px-3 text-[13px] font-semibold",
              dark
                ? on
                  ? "bg-[#f4f4f5] text-[#0a0a0a]"
                  : "text-[#a1a1aa] hover:text-white"
                : on
                  ? "bg-[var(--text)] text-[var(--bg)]"
                  : "bg-surface text-fg hover:bg-surface-2",
            )}
          >
            {t(`noise.mode.${m}` as TKey)}
          </button>
        );
      })}
    </span>
  );

  if (compact) {
    return (
      <span className="inline-flex items-center gap-2">
        <AudioLines size={15} className={dark ? "text-[#a1a1aa]" : "text-muted"} />
        <span className={clsx("text-[13px]", dark ? "text-[#a1a1aa]" : "text-muted")}>{t("noise.title")}</span>
        {buttons}
      </span>
    );
  }

  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="flex items-center gap-2 font-medium">
          <AudioLines size={16} /> {t("noise.title")}
        </span>
        {buttons}
      </div>
      <p className="text-[13px] leading-relaxed text-[var(--text-2)]">{t(`noise.hint.${value.mode}` as TKey)}</p>
      <label className={clsx("flex items-start gap-2.5 text-[13px]", value.mode !== "on" && "opacity-60")}>
        <input
          type="checkbox"
          className="mt-0.5 h-[16px] w-[16px] shrink-0 accent-[var(--text)]"
          checked={value.krisp}
          disabled={q.isLoading}
          onChange={(e) => save.mutate({ ...value, krisp: e.target.checked })}
        />
        <span>
          <span className="font-medium">{t("noise.krisp")}</span>
          <span className="block text-[var(--text-2)]">{t("noise.krispHint")}</span>
        </span>
      </label>
      <p className="text-[12px] text-muted">{t("noise.nextCall")}</p>
    </div>
  );
}
