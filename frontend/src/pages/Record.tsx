import { Recorder } from "../components/Recorder";
import { useT } from "../i18n";

export default function Record() {
  const t = useT();
  return (
    <div className="scroll-thin flex flex-1 flex-col items-center justify-center overflow-y-auto px-4 py-12">
      <h1 className="sr-only">{t("rec.title")}</h1>
      <Recorder />
    </div>
  );
}
