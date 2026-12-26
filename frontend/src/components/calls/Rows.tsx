import clsx from "clsx";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** The database look shared by Clients and Calls: a line of column names, then one clickable line per row.
 * On a phone only the first two columns and the colored dot are shown. */
const GRID =
  "grid items-center gap-x-4 px-4 sm:px-6 grid-cols-[minmax(0,1fr)_auto_12px] md:grid-cols-[minmax(0,1.1fr)_minmax(0,1.1fr)_minmax(0,1.7fr)_minmax(0,1fr)_150px]";
const HIDE = "hidden md:block";

export function RowsHead({ cols }: { cols: string[] }) {
  return (
    <div className={clsx(GRID, "sticky top-0 z-10 h-10 border-b border-line bg-surface-2")}>
      {cols.map((c, i) => (
        <div key={c} className={clsx("lbl truncate", i > 1 && HIDE)}>
          {c}
        </div>
      ))}
    </div>
  );
}

export function Row({ to, state, cells, bold, dim }: { to: string; state?: unknown; cells: ReactNode[]; bold?: boolean; dim?: boolean }) {
  return (
    <Link
      to={to}
      state={state}
      className={clsx(GRID, "min-h-[54px] border-b border-[var(--row-line)] py-2 text-[15px] text-fg no-underline transition-colors hover:bg-surface-2", bold && "font-bold", dim && "text-muted")}
    >
      {cells.map((c, i) => (
        <div key={i} className={clsx("min-w-0 truncate", (i === 2 || i === 3) && HIDE)}>
          {c}
        </div>
      ))}
    </Link>
  );
}

export function RowsLoading() {
  return (
    <div className="space-y-3 p-6">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="shimmer h-11" />
      ))}
    </div>
  );
}
