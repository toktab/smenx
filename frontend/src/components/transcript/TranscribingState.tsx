import { motion } from "framer-motion";
import { useEffect, useState } from "react";
import { useT } from "../../i18n";

/** Calm "Transcribing…" state: soft animated waveform + shimmer lines + rotating status text. */
export function TranscribingState({ durationMs, startedAt }: { durationMs: number | null; startedAt: string | null }) {
  const t = useT();
  const [, tick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(id);
  }, []);
  // rough expectation: Scribe takes a few seconds plus a fraction of the audio length
  const expected = 8000 + (durationMs ?? 60_000) * 0.15;
  const since = startedAt ? Date.now() - new Date(startedAt).getTime() : 0;
  const label = since < 3000 ? t("tr.uploading") : since < expected * 0.8 ? t("tr.listening") : t("tr.almost");
  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-col items-center px-4 py-16" role="status" aria-busy="true">
      <div className="mb-6 flex h-14 items-center gap-1.5" aria-hidden>
        {Array.from({ length: 24 }).map((_, i) => (
          <motion.span
            key={i}
            className="w-1.5 rounded-full bg-accent"
            animate={{ height: [8, 18 + ((i * 7) % 30), 8], opacity: [0.4, 1, 0.4] }}
            transition={{ duration: 1.4, repeat: Infinity, delay: i * 0.06, ease: "easeInOut" }}
          />
        ))}
      </div>
      <h2 className="text-xl">{label}</h2>
      <p className="mt-2 text-center text-sm text-muted">{t("tr.tip")}</p>
      <div className="mt-10 w-full space-y-4">
        {[92, 100, 84, 96, 70].map((w, i) => (
          <div key={i} className="shimmer h-5" style={{ width: `${w}%`, animationDelay: `${i * 0.12}s` }} />
        ))}
      </div>
    </div>
  );
}
