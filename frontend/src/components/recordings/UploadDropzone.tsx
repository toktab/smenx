import { AnimatePresence, motion } from "framer-motion";
import { CloudUpload } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ApiError, uploadRecording, type Recording } from "../../api/client";
import { useHealth } from "../../api/hooks";
import { useT } from "../../i18n";
import { useSettings } from "../../stores/settingsStore";
import { Modal } from "../ui/Popover";
import { toast } from "../ui/Toasts";

export const ACCEPTED_EXT = ["mp3", "wav", "m4a", "aac", "ogg", "opus", "webm", "flac", "mp4", "mov"];
const ACCEPT_ATTR = ACCEPTED_EXT.map((e) => "." + e).join(",") + ",audio/*,video/mp4,video/quicktime";

export function checkFile(file: File, maxMb: number): "badType" | "tooLarge" | null {
  const ext = file.name.includes(".") ? file.name.split(".").pop()!.toLowerCase() : "";
  const mimeOk = !file.type || file.type.startsWith("audio/") || file.type.startsWith("video/");
  if (!ACCEPTED_EXT.includes(ext) || !mimeOk) return "badType";
  if (file.size > maxMb * 1024 * 1024) return "tooLarge";
  return null;
}

/** Shared upload logic: progress, duplicate prompt, error messages, navigation. */
export function useUploader() {
  const t = useT();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [progress, setProgress] = useState<number | null>(null);
  const [dup, setDup] = useState<{ rec: Recording; retry: () => void } | null>(null);

  const start = useCallback(
    async (blob: Blob, opts: { filename: string; title?: string; source: "upload" | "recording"; force?: boolean }): Promise<boolean> => {
      setProgress(0);
      try {
        const rec = await uploadRecording(blob, { ...opts, model_id: useSettings.getState().stt_model }, setProgress).promise;
        qc.invalidateQueries({ queryKey: ["recordings"] });
        if (rec.duplicate_of) {
          setDup({ rec, retry: () => void start(blob, { ...opts, force: true }) });
          return false;
        }
        qc.setQueryData(["recording", rec.id], rec);
        nav(`/r/${rec.id}`);
        return true;
      } catch (e) {
        const err = e as ApiError;
        toast.error(err.code === "network" ? t("common.backendDown") : `${t("upload.failed")}: ${err.message}`);
        return false;
      } finally {
        setProgress(null);
      }
    },
    [nav, qc, t],
  );

  const dialog = (
    <Modal open={!!dup} onClose={() => setDup(null)} label={t("upload.duplicateTitle")}>
      {dup && (
        <div>
          <h3 className="mb-2 text-lg">{t("upload.duplicateTitle")}</h3>
          <p className="mb-6 text-muted">{t("upload.duplicateBody", { title: dup.rec.title })}</p>
          <div className="flex justify-end gap-2">
            <button
              className="btn"
              onClick={() => {
                const r = dup.retry;
                setDup(null);
                r();
              }}
            >
              {t("upload.transcribeAgain")}
            </button>
            <button className="btn btn-primary" autoFocus onClick={() => nav(`/r/${dup.rec.id}`)}>
              {t("upload.openExisting")}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );

  return { start, progress, dialog };
}

export function UploadDropzone() {
  const t = useT();
  const health = useHealth();
  const maxMb = health.data?.max_upload_mb ?? 500;
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const { start, progress, dialog } = useUploader();

  const handle = (file: File | undefined) => {
    if (!file) return;
    const problem = checkFile(file, maxMb);
    if (problem === "badType") return toast.error(t("upload.badType"));
    if (problem === "tooLarge") return toast.error(t("upload.tooLarge", { max: maxMb }));
    void start(file, { filename: file.name, source: "upload" });
  };

  const busy = progress !== null;
  return (
    <>
      <motion.button
        type="button"
        whileTap={{ scale: 0.985 }}
        disabled={busy}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          handle(e.dataTransfer.files[0]);
        }}
        className={clsx(
          "card group relative flex min-h-[180px] w-full flex-col items-center justify-center gap-4 overflow-hidden p-8 text-center transition-all duration-200",
          over ? "border-accent" : "hover:border-[color-mix(in_srgb,var(--accent)_40%,var(--border))]",
        )}
        style={over ? { boxShadow: "0 0 0 4px var(--accent-soft), var(--shadow-lg)" } : undefined}
        aria-label={t("home.upload")}
      >
        <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-accent-soft text-accent transition-transform duration-200 group-hover:-translate-y-0.5">
          <CloudUpload size={30} />
        </div>
        <div>
          <div className="text-xl font-semibold">{over ? t("home.uploadDrop") : t("home.upload")}</div>
          <div className="mt-1 text-sm text-muted">{t("home.uploadHint")}</div>
        </div>
        <AnimatePresence>
          {busy && (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-x-8 bottom-6">
              <div className="mb-2 flex justify-between text-xs text-muted">
                <span>{t("upload.uploading")}</span>
                <span className="tabular">{Math.round((progress ?? 0) * 100)}%</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-valuenow={Math.round((progress ?? 0) * 100)}>
                <div className="h-full rounded-full bg-accent transition-[width] duration-150" style={{ width: `${(progress ?? 0) * 100}%` }} />
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </motion.button>
      <input
        ref={input}
        type="file"
        accept={ACCEPT_ATTR}
        className="hidden"
        onChange={(e) => {
          handle(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {dialog}
    </>
  );
}
