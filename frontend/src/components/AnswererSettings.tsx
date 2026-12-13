import { Bot, Building2, Check, Hand, Loader2, MessageSquareQuote, X } from "lucide-react";
import { useEffect, useState } from "react";
import { create } from "zustand";
import clsx from "clsx";
import { type AnswererProfile, useProfile, useSaveProfile, useVoices } from "../api/answerHooks";
import { clearTtsCache } from "../api/answerHooks";
import { useT } from "../i18n";
import { Modal } from "./Popover";
import { toast } from "./Toasts";

export const useAnswererSettings = create<{ open: boolean; set: (open: boolean) => void }>((set) => ({
  open: false,
  set: (open) => set({ open }),
}));

type Tab = "business" | "greeting" | "closing";

/** Header button (next to Settings) that opens the AI answerer settings. */
export function AnswererSettingsButton() {
  const t = useT();
  return (
    <button className="btn btn-ghost btn-icon" onClick={() => useAnswererSettings.getState().set(true)} aria-label={t("ans.settings")} title={t("ans.settings")}>
      <Bot size={18} />
    </button>
  );
}

export function AnswererSettingsModal() {
  const t = useT();
  const open = useAnswererSettings((s) => s.open);
  const close = () => useAnswererSettings.getState().set(false);
  const profile = useProfile();
  const save = useSaveProfile();
  const voices = useVoices(open);
  const [tab, setTab] = useState<Tab>("business");
  const [draft, setDraft] = useState<AnswererProfile>({ business: "", greeting: "", closing: "", voice: null });

  useEffect(() => {
    if (open && profile.data) setDraft(profile.data);
  }, [open, profile.data]);

  const dirty = JSON.stringify(draft) !== JSON.stringify(profile.data);
  const tabs: { id: Tab; icon: React.ReactNode; label: string }[] = [
    { id: "business", icon: <Building2 size={15} />, label: t("ans.tab.business") },
    { id: "greeting", icon: <Hand size={15} />, label: t("ans.tab.greeting") },
    { id: "closing", icon: <MessageSquareQuote size={15} />, label: t("ans.tab.closing") },
  ];
  const field = tab === "business" ? "business" : tab;
  const placeholder = t(`ans.ph.${tab}`);

  return (
    <Modal open={open} onClose={close} label={t("ans.settings")} className="max-w-2xl">
      <div className="mb-4 flex items-center gap-2">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent-soft text-accent">
          <Bot size={18} />
        </div>
        <div>
          <h3 className="text-base">{t("ans.settings")}</h3>
          <p className="text-xs text-muted">{t("ans.settingsHint")}</p>
        </div>
        <button className="btn btn-ghost btn-icon ml-auto" onClick={close} aria-label={t("common.close")}>
          <X size={16} />
        </button>
      </div>
      <div className="tb-group mb-3 w-fit">
        {tabs.map((x) => (
          <button key={x.id} className={clsx("tb-btn", tab === x.id && "tb-on")} onClick={() => setTab(x.id)}>
            {x.icon} {x.label}
          </button>
        ))}
      </div>
      <p className="mb-2 text-[13px] text-muted">{t(`ans.help.${tab}`)}</p>
      <textarea
        className="input min-h-[260px] w-full resize-y p-3 text-sm leading-relaxed"
        value={draft[field]}
        placeholder={placeholder}
        onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
        onKeyDown={(e) => e.stopPropagation()}
        maxLength={tab === "business" ? 20000 : 2000}
      />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-[13px] text-muted">
          {t("ans.voice")}
          <select
            className="input h-8 px-2 text-[13px]"
            value={draft.voice ?? ""}
            onChange={(e) => setDraft({ ...draft, voice: e.target.value || null })}
          >
            <option value="">{voices.data ? `${t("models.auto")} — ${voices.data.voices.find((v) => v.id === voices.data!.default)?.name.split(" - ")[0] ?? ""}` : t("models.auto")}</option>
            {voices.data?.voices.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </label>
        <div className="ml-auto flex gap-2">
          <button className="btn btn-ghost" onClick={close}>
            {t("common.cancel")}
          </button>
          <button
            className="btn btn-primary"
            disabled={!dirty || save.isPending}
            onClick={() =>
              save.mutate(draft, {
                onSuccess: () => {
                  if (draft.voice !== profile.data?.voice) clearTtsCache();
                  toast.success(t("ans.saved"));
                  close();
                },
                onError: (e) => toast.error(e.message),
              })
            }
          >
            {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} {t("common.save")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
