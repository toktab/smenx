import { FileAudio, Loader2, Mic, MoreHorizontal, Pencil, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import clsx from "clsx";
import type { Recording, Status } from "../../api/client";
import { useDelete, useRename, useRetranscribe } from "../../api/hooks";
import { useT } from "../../i18n";
import { formatDate, formatTime } from "../../lib/format";
import { useSettings } from "../../stores/settingsStore";
import { Modal, Popover } from "../ui/Popover";
import { toast } from "../ui/Toasts";

const statusColor: Record<Status, string> = {
  uploaded: "var(--text-muted)",
  transcribing: "var(--accent)",
  ready: "var(--success)",
  failed: "var(--danger)",
};

export function StatusChip({ status }: { status: Status }) {
  const t = useT();
  return (
    <span className="chip" style={{ color: statusColor[status] }}>
      {status === "transcribing" ? <Loader2 size={12} className="animate-spin" /> : <span className="h-1.5 w-1.5 rounded-full" style={{ background: statusColor[status] }} />}
      {t(`status.${status}` as const)}
    </span>
  );
}

export function RecordingRow({ rec, actions = true }: { rec: Recording; actions?: boolean }) {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const rename = useRename();
  const del = useDelete();
  const retr = useRetranscribe();
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(rec.title);
  const [confirm, setConfirm] = useState(false);

  const saveTitle = () => {
    setEditing(false);
    const v = title.trim();
    if (v && v !== rec.title) rename.mutate({ id: rec.id, title: v }, { onError: (e) => toast.error(e.message) });
    else setTitle(rec.title);
  };

  return (
    <div className="group relative flex items-center gap-4 rounded-[14px] border border-transparent px-4 py-3 transition-colors hover:border-line hover:bg-surface">
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-surface-2 text-muted">
        {rec.source === "recording" ? <Mic size={18} /> : <FileAudio size={18} />}
      </div>
      <div className="min-w-0 flex-1">
        {editing ? (
          <input
            className="input h-8 w-full"
            value={title}
            autoFocus
            onChange={(e) => setTitle(e.target.value)}
            onBlur={saveTitle}
            onKeyDown={(e) => {
              if (e.key === "Enter") saveTitle();
              if (e.key === "Escape") {
                setTitle(rec.title);
                setEditing(false);
              }
            }}
          />
        ) : (
          <Link to={`/r/${rec.id}`} className="block truncate font-medium after:absolute after:inset-0 after:content-['']">
            {rec.title}
          </Link>
        )}
        <div className="mt-0.5 flex items-center gap-2 text-xs text-muted">
          <span>{formatDate(rec.created_at, lang)}</span>
          <span>·</span>
          <span className="tabular">{formatTime(rec.duration_ms)}</span>
        </div>
        {rec.preview && <div className="mt-1 truncate text-sm text-muted">{rec.preview}</div>}
        {rec.status === "failed" && rec.error_message && <div className="mt-1 truncate text-sm text-danger">{rec.error_message}</div>}
      </div>
      <div className="relative z-10 flex items-center gap-2">
        <StatusChip status={rec.status} />
        {actions && (
          <Popover
            label="Actions"
            trigger={() => (
              <button className={clsx("btn btn-ghost btn-icon h-8 w-8")} aria-label="Actions">
                <MoreHorizontal size={16} />
              </button>
            )}
          >
            {(close) => (
              <>
                <button
                  className="menu-item"
                  onClick={() => {
                    close();
                    setEditing(true);
                  }}
                >
                  <Pencil size={15} /> {t("lib.rename")}
                </button>
                <button
                  className="menu-item"
                  disabled={rec.status === "transcribing"}
                  onClick={() => {
                    close();
                    retr.mutate({ id: rec.id }, { onError: (e) => toast.error(e.message) });
                  }}
                >
                  <RefreshCw size={15} /> {t("lib.retranscribe")}
                </button>
                <button
                  className="menu-item text-danger"
                  onClick={() => {
                    close();
                    setConfirm(true);
                  }}
                >
                  <Trash2 size={15} /> {t("lib.delete")}
                </button>
              </>
            )}
          </Popover>
        )}
      </div>
      <Modal open={confirm} onClose={() => setConfirm(false)} label={t("lib.delete")}>
        <p className="mb-6">{t("lib.deleteConfirm", { title: rec.title })}</p>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={() => setConfirm(false)}>
            {t("common.cancel")}
          </button>
          <button
            className="btn btn-primary"
            style={{ background: "var(--danger)" }}
            onClick={() => {
              setConfirm(false);
              del.mutate(rec.id, { onError: (e) => toast.error(e.message) });
            }}
          >
            {t("common.delete")}
          </button>
        </div>
      </Modal>
    </div>
  );
}
