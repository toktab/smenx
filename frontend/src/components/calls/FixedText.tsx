import { useState } from "react";
import { useT } from "../../i18n";

type Part = { text: string; heard?: string };

/** Word-level difference between what speech recognition heard and the fixed text. */
export function fixedParts(heard: string, text: string): Part[] {
  const a = heard.split(/\s+/).filter(Boolean);
  const b = text.split(/\s+/).filter(Boolean);
  const n = a.length;
  const m = b.length;
  // longest common subsequence of words
  const L: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const parts: Part[] = [];
  let i = 0;
  let j = 0;
  let gotA: string[] = [];
  let gotB: string[] = [];
  const flush = () => {
    if (gotB.length || gotA.length) parts.push({ text: gotB.join(" "), heard: gotA.join(" ") || "…" });
    gotA = [];
    gotB = [];
  };
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) {
      flush();
      parts.push({ text: b[j] });
      i++;
      j++;
    } else if (j < m && (i >= n || L[i][j + 1] >= L[i + 1][j])) gotB.push(b[j++]);
    else gotA.push(a[i++]);
  }
  flush();
  return parts.filter((p) => p.text || p.heard);
}

/** The caller's line, with words the AI fixed marked; click one to see what was heard. */
export function FixedText({ text, heard, className }: { text: string; heard?: string; className?: string }) {
  const t = useT();
  const [open, setOpen] = useState<number | null>(null);
  if (!heard || heard === text) return <span className={className}>{text}</span>;
  const parts = fixedParts(heard, text);
  return (
    <span className={className}>
      {parts.map((p, k) => (
        <span key={k}>
          {k > 0 && " "}
          {p.heard === undefined ? (
            p.text
          ) : (
            <>
              <button
                type="button"
                title={`${t("calls.heardAs")}: ${p.heard}`}
                onClick={(e) => {
                  e.stopPropagation();
                  setOpen(open === k ? null : k);
                }}
                className="cursor-help underline decoration-dotted decoration-[var(--accent)] underline-offset-4"
              >
                {p.text || "∅"}
              </button>
              {open === k && (
                <span className="ml-1 rounded bg-surface-2 px-1 text-xs text-muted">
                  {t("calls.heardAs")}: <s>{p.heard}</s>
                </span>
              )}
            </>
          )}
        </span>
      ))}
    </span>
  );
}
