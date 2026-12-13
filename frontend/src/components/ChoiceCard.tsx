import { motion } from "framer-motion";
import { Mic } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useT } from "../i18n";

export function RecordChoiceCard() {
  const t = useT();
  const nav = useNavigate();
  return (
    <motion.button
      type="button"
      whileTap={{ scale: 0.985 }}
      onClick={() => nav("/record")}
      className="card group flex min-h-[260px] w-full flex-col items-center justify-center gap-4 p-8 text-center transition-all duration-200 hover:border-[color-mix(in_srgb,var(--record)_40%,var(--border))]"
      aria-label={t("home.record")}
    >
      <div className="relative flex h-16 w-16 items-center justify-center rounded-full text-white" style={{ background: "var(--record)" }}>
        <span className="soft-pulse absolute inset-0 rounded-full" style={{ ["--accent" as any]: "var(--record)" }} />
        <Mic size={28} />
      </div>
      <div>
        <div className="text-xl font-semibold">{t("home.record")}</div>
        <div className="mt-1 text-sm text-muted">{t("home.recordHint")}</div>
      </div>
    </motion.button>
  );
}
