import { useT, type TKey } from "../../i18n";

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

/** Keyboard shortcuts of the transcript editor, shown on the Settings page. */
export function ShortcutsList() {
  const t = useT();
  return (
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
  );
}
