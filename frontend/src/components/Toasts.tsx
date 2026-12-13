import { AnimatePresence, motion } from "framer-motion";
import { CheckCircle2, Info, TriangleAlert, X } from "lucide-react";
import { create } from "zustand";

type Kind = "info" | "success" | "error";
interface Toast {
  id: number;
  kind: Kind;
  text: string;
}

interface ToastState {
  toasts: Toast[];
  push: (kind: Kind, text: string, ms?: number) => void;
  dismiss: (id: number) => void;
}

let n = 0;
export const useToasts = create<ToastState>((set, get) => ({
  toasts: [],
  push: (kind, text, ms = 4500) => {
    const id = ++n;
    set((s) => ({ toasts: [...s.toasts.filter((t) => t.text !== text), { id, kind, text }].slice(-4) }));
    setTimeout(() => get().dismiss(id), ms);
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));

export const toast = {
  info: (t: string) => useToasts.getState().push("info", t),
  success: (t: string) => useToasts.getState().push("success", t, 2500),
  error: (t: string) => useToasts.getState().push("error", t, 7000),
};

const icons = { info: Info, success: CheckCircle2, error: TriangleAlert };
const colors = { info: "var(--accent)", success: "var(--success)", error: "var(--danger)" };

export function Toasts() {
  const { toasts, dismiss } = useToasts();
  return (
    <div className="pointer-events-none fixed bottom-28 left-1/2 z-[100] flex -translate-x-1/2 flex-col items-center gap-2" aria-live="polite">
      <AnimatePresence>
        {toasts.map((t) => {
          const Icon = icons[t.kind];
          return (
            <motion.div
              key={t.id}
              layout
              initial={{ opacity: 0, y: 12, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8 }}
              transition={{ duration: 0.18, ease: "easeOut" }}
              className="card pointer-events-auto flex max-w-[min(560px,90vw)] items-center gap-3 px-4 py-3 text-sm"
              role={t.kind === "error" ? "alert" : "status"}
            >
              <Icon size={18} style={{ color: colors[t.kind], flexShrink: 0 }} />
              <span>{t.text}</span>
              <button className="btn btn-ghost btn-icon ml-1 h-7 w-7" aria-label="Close" onClick={() => dismiss(t.id)}>
                <X size={14} />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}

/** Screen-reader announcements ("Transcription ready"). */
export const useAnnouncer = create<{ text: string; say: (t: string) => void }>((set) => ({
  text: "",
  say: (text) => {
    set({ text: "" });
    setTimeout(() => set({ text }), 50);
  },
}));

export function LiveRegion() {
  const text = useAnnouncer((s) => s.text);
  return (
    <div aria-live="polite" className="sr-only">
      {text}
    </div>
  );
}
