import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { useRecording } from "../api/hooks";
import { AnswerConversation } from "../components/transcript/AnswerConversation";
import { useT } from "../i18n";

/** Full-tab view of the AI answerer: just the conversation, no waveform or editor. */
export default function Answer() {
  const { id } = useParams<{ id: string }>();
  const t = useT();
  const rec = useRecording(id);
  const r = rec.data;
  const tid = r?.transcript?.id;
  return (
    <div className="flex min-h-0 flex-1 flex-col px-4 pt-4 sm:px-6">
      <div className="mx-auto mb-1 flex w-full max-w-3xl items-center gap-2 text-sm text-muted">
        <Link to={`/r/${id}`} className="flex items-center gap-1 hover:text-fg">
          <ArrowLeft size={15} /> {r?.title ?? ""}
        </Link>
      </div>
      {r && tid ? (
        <AnswerConversation recordingId={r.id} tid={tid} mode="page" />
      ) : (
        <div className="flex flex-1 items-center justify-center text-muted">{rec.isError ? t("common.notFound") : "…"}</div>
      )}
    </div>
  );
}
