import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, DatabaseBackup, Download, Loader2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useT } from "../../i18n";
import { Modal } from "../ui/Popover";
import { toast } from "../ui/Toasts";

/** Settings section: export everything to a .zip, or import a .zip (replaces all data). */
export function BackupSection() {
  const t = useT();
  const qc = useQueryClient();
  const [audio, setAudio] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const doImport = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/backup/import", { method: "POST", body: fd });
      const body = await r.json().catch(() => null);
      if (!r.ok) throw new Error(body?.error?.message ?? `Error ${r.status}`);
      const n = body.counts?.recordings ?? 0;
      toast.success(t("backup.imported", { n }));
      setFile(null);
      await qc.invalidateQueries();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2 rounded-[10px] bg-surface-2 p-3">
      <h4 className="flex items-center gap-1.5 font-semibold">
        <DatabaseBackup size={15} /> {t("backup.title")}
      </h4>
      <p className="text-xs leading-relaxed text-muted">{t("backup.hint")}</p>
      <label className="flex items-center gap-2 text-[13px]">
        <input type="checkbox" checked={audio} onChange={(e) => setAudio(e.target.checked)} />
        {t("backup.includeAudio")}
      </label>
      <div className="flex gap-2">
        <a className="btn flex-1 justify-center" href={`/api/backup/export?audio=${audio}`} download>
          <Download size={15} /> {t("backup.export")}
        </a>
        <button className="btn flex-1 justify-center" onClick={() => input.current?.click()}>
          <Upload size={15} /> {t("backup.import")}
        </button>
        <input
          ref={input}
          type="file"
          accept=".zip,application/zip"
          className="hidden"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            e.target.value = "";
          }}
        />
      </div>

      <Modal open={!!file} onClose={() => !busy && setFile(null)} label={t("backup.import")}>
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-warning/15 text-warning">
            <AlertTriangle size={20} />
          </div>
          <div className="min-w-0">
            <h3 className="text-base">{t("backup.confirmTitle")}</h3>
            <p className="mt-1 break-all text-sm font-medium">{file?.name}</p>
            <p className="mt-2 text-sm leading-relaxed text-muted">{t("backup.confirmBody")}</p>
          </div>
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button className="btn btn-ghost" disabled={busy} onClick={() => setFile(null)}>
            {t("common.cancel")}
          </button>
          <button className="btn btn-primary" disabled={busy} onClick={doImport}>
            {busy ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} {t("backup.confirmButton")}
          </button>
        </div>
      </Modal>
    </div>
  );
}
