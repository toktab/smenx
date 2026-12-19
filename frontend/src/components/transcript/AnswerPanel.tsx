import { motion } from "framer-motion";
import { useT } from "../../i18n";
import { AnswerConversation } from "./AnswerConversation";

/** Side panel on the transcript page. */
export function AnswerPanel({ recordingId, tid, onClose }: { recordingId: string; tid: number; onClose: () => void }) {
  const t = useT();
  return (
    <motion.aside
      initial={{ opacity: 0, x: 24 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 24 }}
      className="flex min-h-0 w-full flex-col border-l border-border bg-surface lg:w-[460px]"
      aria-label={t("ans.title")}
    >
      <AnswerConversation recordingId={recordingId} tid={tid} mode="side" onClose={onClose} />
    </motion.aside>
  );
}
