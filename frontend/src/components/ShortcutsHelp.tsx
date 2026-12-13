import { HelpCircle } from "lucide-react";
import { useT, type TKey } from "../i18n";
import { Popover } from "./Popover";

const rows: [string[], TKey][] = [
  [["Space"], "shortcuts.play"],
  [["←", "→"], "shortcuts.seek"],
  [["Enter", "F2"], "shortcuts.edit"],
  [["Esc"], "shortcuts.cancel"],
  [["Ctrl+Z", "Ctrl+Y"], "shortcuts.undo"],
  [["Tab"], "shortcuts.tab"],
  [["N"], "shortcuts.next"],
  [["Ctrl+F"], "shortcuts.search"],
  [["Shift+Click"], "shortcuts.select"],
  [["Right-click"], "shortcuts.context"],
];

export function ShortcutsHelp() {
  const t = useT();
  return (
    <Popover
      label={t("nav.help")}
      trigger={() => (
        <button className="btn btn-ghost btn-icon" aria-label={t("nav.help")} title={t("nav.help")}>
          <HelpCircle size={18} />
        </button>
      )}
      className="w-[340px] p-4"
    >
      {() => (
        <div>
          <h3 className="mb-3 text-sm">{t("shortcuts.title")}</h3>
          <ul className="space-y-2 text-sm">
            {rows.map(([keys, label]) => (
              <li key={label} className="flex items-center justify-between gap-4">
                <span className="text-muted">{t(label)}</span>
                <span className="flex shrink-0 gap-1">
                  {keys.map((k) => (
                    <span key={k} className="kbd">
                      {k}
                    </span>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Popover>
  );
}
