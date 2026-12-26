import clsx from "clsx";
import { Loader2 } from "lucide-react";
import type { Level } from "../../api/callHooks";
import { useT } from "../../i18n";

const dot: Record<Exclude<Level, "checking">, string> = { green: "bg-[#16a34a]", yellow: "bg-[#eab308]", red: "bg-[#dc2626]" };
const ink: Record<Level, string> = { green: "text-green", yellow: "text-orange", red: "text-red", checking: "text-muted" };

/** How sure a value is: a colored dot with its word. short: on a phone only the dot (in the lists). */
export function LevelMark({ level, className, short }: { level: Level; className?: string; short?: boolean }) {
  const t = useT();
  return (
    <span className={clsx("inline-flex items-center gap-2 whitespace-nowrap text-[13px] font-semibold", ink[level], className)}>
      {level === "checking" ? <Loader2 size={12} className="animate-spin" /> : <span className={clsx("h-2.5 w-2.5 shrink-0 rounded-full", dot[level])} />}
      <span className={clsx(short && "sr-only md:not-sr-only")}>{t(`level.${level}`)}</span>
    </span>
  );
}
