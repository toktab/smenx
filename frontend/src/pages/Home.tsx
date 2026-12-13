import { motion } from "framer-motion";
import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useRecordings } from "../api/hooks";
import { RecordChoiceCard } from "../components/ChoiceCard";
import { ModelPickers } from "../components/ModelPicker";
import { RecordingRow } from "../components/RecordingRow";
import { UploadDropzone } from "../components/UploadDropzone";
import { useT } from "../i18n";

export default function Home() {
  const t = useT();
  const recent = useRecordings({ page: 1, page_size: 5 });
  return (
    <div className="scroll-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl px-4 pb-24 pt-14 sm:px-6 sm:pt-20">
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease: "easeOut" }} className="mb-12 text-center">
          <h1 className="text-4xl sm:text-5xl">{t("home.title")}</h1>
          <p className="mx-auto mt-4 max-w-xl text-[17px] leading-relaxed text-muted">{t("home.subtitle")}</p>
        </motion.div>
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3, delay: 0.05, ease: "easeOut" }}
        >
          <ModelPickers />
          <div className="grid gap-5 md:grid-cols-2">
          <UploadDropzone />
          <RecordChoiceCard />
          </div>
        </motion.div>

        <section className="mt-14">
          <div className="mb-3 flex items-center justify-between px-1">
            <h2 className="text-lg">{t("home.recent")}</h2>
            <Link to="/library" className="flex items-center gap-1 text-sm text-muted hover:text-fg">
              {t("home.seeAll")} <ArrowRight size={14} />
            </Link>
          </div>
          {recent.data?.items.length ? (
            <div className="space-y-1">
              {recent.data.items.map((r) => (
                <RecordingRow key={r.id} rec={r} />
              ))}
            </div>
          ) : recent.isLoading ? (
            <div className="space-y-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="shimmer h-16" />
              ))}
            </div>
          ) : (
            <p className="px-1 text-muted">{t("home.empty")}</p>
          )}
        </section>
      </div>
    </div>
  );
}
