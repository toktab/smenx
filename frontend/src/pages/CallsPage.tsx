import clsx from "clsx";
import { AlertTriangle, Check, Loader2, Phone, PhoneCall, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useCall, useCalls, useDeleteCall, useMarkCall, useResummarize, type Call } from "../api/callHooks";
import { activeTurn, CallPlayerBar, useCallPlayer, type CallPlayerState } from "../components/calls/CallPlayer";
import { FixedText } from "../components/calls/FixedText";
import { NumberMoments } from "../components/calls/NumberMoments";
import { Modal } from "../components/ui/Popover";
import { toast } from "../components/ui/Toasts";
import { useT, type TKey } from "../i18n";
import { formatDate, formatPhone, formatTime } from "../lib/format";
import { useSettings } from "../stores/settingsStore";

const MOODS = ["positive", "neutral", "negative", "angry"];
const CATS = ["question", "appointment", "callback", "message", "complaint", "other"];
const moodColor: Record<string, string> = {
  positive: "var(--success)",
  neutral: "var(--text-muted)",
  negative: "var(--warning)",
  angry: "var(--danger)",
};

function duration(s: number | null) {
  if (s == null) return "";
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function CategoryChip({ cat }: { cat: string }) {
  const t = useT();
  return <span className="chip">{t(`calls.cat.${CATS.includes(cat) ? cat : "other"}` as TKey)}</span>;
}

function CallRow({ c, active, onOpen }: { c: Call; active: boolean; onOpen: () => void }) {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const n = c.note;
  return (
    <button
      onClick={onOpen}
      className={clsx(
        "flex w-full items-start gap-3 rounded-[14px] border px-4 py-3 text-left transition-colors",
        active ? "border-line bg-surface" : "border-transparent hover:border-line hover:bg-surface",
      )}
    >
      <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-surface-2 text-muted">
        <Phone size={18} />
        {!c.is_read && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-accent" aria-label="new" />}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className={clsx("truncate", !c.is_read && "font-semibold")}>{n?.client_name || c.caller_number || t("calls.unknownCaller")}</span>
          {n?.follow_up && <span className="chip" style={{ color: "var(--warning)" }}>{t("calls.followUp")}</span>}
          {c.status === "live" && <span className="chip" style={{ color: "var(--danger)" }}>● {t("calls.live")}</span>}
          {c.numbers_open > 0 && <span className="chip" style={{ color: "var(--warning)" }}># {t("calls.numbers.toCheck", { n: c.numbers_open })}</span>}
        </div>
        <div className="mt-0.5 flex items-center gap-2 text-xs text-muted">
          <span>{formatDate(c.started_at ?? c.created_at, lang)}</span>
          {c.duration_s != null && (
            <>
              <span>·</span>
              <span className="tabular">{duration(c.duration_s)}</span>
            </>
          )}
        </div>
        <div className="mt-1 line-clamp-2 text-sm text-muted">
          {c.status === "pending" ? (
            <span className="flex items-center gap-1.5">
              <Loader2 size={13} className="animate-spin" /> {t("calls.pending")}
            </span>
          ) : c.status === "failed" ? (
            <span className="text-danger">{t("calls.failed")}</span>
          ) : n?.empty ? (
            t("calls.noSpeech")
          ) : (
            n?.summary
          )}
        </div>
      </div>
    </button>
  );
}

const JUMP_BEFORE_S = 0.3; // start a moment early so the first sound isn't cut

function Field({
  label,
  value,
  extra,
  moments,
  player,
  tabular,
}: {
  label: string;
  value?: string;
  extra?: string;
  moments?: number[];
  player?: CallPlayerState;
  tabular?: boolean;
}) {
  const t = useT();
  if (!value) return null;
  const jumps = player?.hasAudio ? moments ?? [] : [];
  return (
    <div className="rounded-[10px] bg-surface-2 px-3 py-2">
      <div className="text-xs text-muted">{label}</div>
      <div className={clsx("mt-0.5", tabular && "tabular")}>
        {value}
        {extra && <span className="ml-1.5 text-xs text-muted">({extra})</span>}
      </div>
      {jumps.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5">
          {jumps.map((at, i) => (
            <button
              key={i}
              type="button"
              className="text-xs text-[#3b9bff] hover:underline"
              title={`${t("calls.jumpHint")} · ${formatTime(at * 1000)}`}
              onClick={() => player!.seek(Math.max(0, at - JUMP_BEFORE_S), true)}
            >
              {t("calls.jump")} ({i + 1})
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** The callback number in 5XX XX XX XX form: a number a person checked, else the note's, else the caller ID. */
function callbackNumber(c: Call): { value?: string; extra?: string } {
  const verified = c.numbers?.find((x) => x.verified)?.verified;
  if (verified) return { value: formatPhone(verified) || verified };
  if (c.callback_digits) return { value: formatPhone(c.callback_digits), extra: c.callback_extra || undefined };
  if (c.note?.callback_number) return { value: c.note.callback_number };
  return { value: c.caller_number ? formatPhone(c.caller_number) : undefined };
}

/** Every time the caller said their number: the phone agent's exact moments, else the note AI's. */
function numberMoments(c: Call): number[] {
  const marked = (c.numbers ?? []).filter((x) => x.kind === "phone").map((x) => x.start);
  return marked.length ? marked.sort((a, b) => a - b) : c.note?.moments?.number ?? [];
}

function CallDetail({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const lang = useSettings((s) => s.language);
  const q = useCall(id);
  const mark = useMarkCall();
  const redo = useResummarize();
  const del = useDeleteCall();
  const [confirm, setConfirm] = useState(false);
  const c = q.data?.call;
  if (!c) return <div className="shimmer h-64" />;
  return <CallDetailBody c={c} onDeleted={onDeleted} mark={mark} redo={redo} del={del} confirm={confirm} setConfirm={setConfirm} lang={lang} />;
}

function CallDetailBody({
  c,
  onDeleted,
  mark,
  redo,
  del,
  confirm,
  setConfirm,
  lang,
}: {
  c: Call;
  onDeleted: () => void;
  mark: ReturnType<typeof useMarkCall>;
  redo: ReturnType<typeof useResummarize>;
  del: ReturnType<typeof useDeleteCall>;
  confirm: boolean;
  setConfirm: (v: boolean) => void;
  lang: string;
}) {
  const t = useT();
  const player = useCallPlayer(c);
  const turns = c.transcript ?? [];
  const current = player.playing || player.time > 0 ? activeTurn(turns, player.time) : -1;
  const turnRefs = useRef<(HTMLDivElement | null)[]>([]);
  useEffect(() => {
    if (current >= 0 && player.playing) turnRefs.current[current]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [current, player.playing]);

  // opening a call marks it as seen
  useEffect(() => {
    if (!c.is_read && c.status !== "pending" && c.status !== "live") mark.mutate({ id: c.id, is_read: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c.id, c.status]);

  const n = c.note;
  const mood = n && MOODS.includes(n.sentiment) ? n.sentiment : null;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start gap-3">
        <div className="mr-auto">
          <h2 className="text-xl">{n?.client_name || c.caller_number || t("calls.unknownCaller")}</h2>
          <div className="mt-1 text-sm text-muted">
            {formatDate(c.started_at ?? c.created_at, lang)}
            {c.duration_s != null && ` · ${duration(c.duration_s)}`}
            {c.caller_number && ` · ${c.caller_number}`}
          </div>
        </div>
        <button className="btn btn-ghost" onClick={() => mark.mutate({ id: c.id, is_read: !c.is_read })}>
          <Check size={16} /> {c.is_read ? t("calls.markUnread") : t("calls.markRead")}
        </button>
        <button className="btn btn-ghost btn-icon" aria-label={t("common.delete")} title={t("common.delete")} onClick={() => setConfirm(true)}>
          <Trash2 size={16} />
        </button>
      </div>

      {c.status === "live" && (
        <div className="flex items-center gap-2" style={{ color: "var(--danger)" }}>
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-[var(--danger)]" /> {t("calls.live")}
        </div>
      )}
      {c.status === "pending" && (
        <div className="flex items-center gap-2 text-muted">
          <Loader2 size={16} className="animate-spin" /> {t("calls.pending")}
        </div>
      )}
      {c.status === "failed" && (
        <div className="flex flex-wrap items-center gap-3 rounded-[10px] bg-danger/10 px-3 py-2 text-sm text-danger">
          <AlertTriangle size={16} /> <span className="mr-auto">{t("calls.failed")}: {c.error_message}</span>
          <button className="btn" disabled={redo.isPending} onClick={() => redo.mutate(c.id, { onError: (e) => toast.error(e.message) })}>
            <RefreshCw size={15} className={clsx(redo.isPending && "animate-spin")} /> {t("calls.retry")}
          </button>
        </div>
      )}

      {n && !n.empty && (
        <div className="card space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-2">
            <CategoryChip cat={n.category} />
            {mood && (
              <span className="chip" style={{ color: moodColor[mood] }}>
                {t(`calls.mood.${mood}` as TKey)}
              </span>
            )}
            {n.follow_up && (
              <span className="chip" style={{ color: "var(--warning)" }}>
                <PhoneCall size={12} /> {t("calls.followUp")}
              </span>
            )}
          </div>
          <p className="text-[17px] leading-relaxed">{n.summary}</p>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label={t("calls.client")} value={n.client_name} moments={n.moments?.name} player={player} />
            <Field label={t("calls.callback")} {...callbackNumber(c)} moments={numberMoments(c)} player={player} tabular />
            <Field label={t("calls.wants")} value={n.wants} moments={n.moments?.wants} player={player} />
            <Field label={t("calls.when")} value={n.wanted_time} moments={n.moments?.time} player={player} />
          </div>
          {n.follow_up_action && <Field label={t("calls.action")} value={n.follow_up_action} />}
          {n.key_points?.length > 0 && (
            <div>
              <div className="mb-1 text-xs text-muted">{t("calls.keyPoints")}</div>
              <ul className="list-disc space-y-1 pl-5">
                {n.key_points.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            </div>
          )}
          {c.status === "done" && (
            <div className="flex items-center justify-between text-xs text-muted">
              <span>{c.note_model}</span>
              <button className="btn btn-ghost h-7 text-xs" disabled={redo.isPending} onClick={() => redo.mutate(c.id, { onError: (e) => toast.error(e.message) })}>
                <RefreshCw size={13} className={clsx(redo.isPending && "animate-spin")} /> {t("calls.retry")}
              </button>
            </div>
          )}
        </div>
      )}

      <NumberMoments c={c} p={player} />

      <div>
        <h3 className="mb-2 text-base">{t("calls.conversation")}</h3>
        <div className="sticky top-0 z-10 mb-3 bg-[var(--bg)] pb-1">
          <CallPlayerBar p={player} />
          {player.hasAudio && turns.some((x) => x.start != null) && <p className="mt-1 text-xs text-muted">{t("calls.clickToJump")}</p>}
        </div>
        {turns.length ? (
          <div className="space-y-2">
            {turns.map((turn, i) => {
              const canJump = player.hasAudio && turn.start != null;
              const muted = turn.role === "ai" ? !player.hearAi : !player.hearClient;
              return (
                <div key={i} ref={(el) => { turnRefs.current[i] = el; }} className={clsx("flex", turn.role === "ai" ? "justify-start" : "justify-end")}>
                  <div
                    role={canJump ? "button" : undefined}
                    tabIndex={canJump ? 0 : undefined}
                    onClick={canJump ? () => player.seek(turn.start!, true) : undefined}
                    onKeyDown={canJump ? (e) => e.key === "Enter" && player.seek(turn.start!, true) : undefined}
                    className={clsx(
                      "max-w-[85%] rounded-[14px] px-3.5 py-2 transition-all",
                      turn.ignored ? "border border-dashed border-[var(--line)] opacity-60" : turn.role === "ai" ? "bg-surface-2" : "bg-accent-soft",
                      canJump && "cursor-pointer hover:ring-1 hover:ring-[var(--line)]",
                      i === current && "ring-2 ring-[var(--accent)]",
                      muted && "opacity-50",
                    )}
                  >
                    <div className="mb-0.5 flex items-center gap-2 text-xs text-muted">
                      <span>{turn.role === "ai" ? t("calls.roleAi") : t("calls.roleClient")}</span>
                      {turn.start != null && <span className="tabular">{formatTime(turn.start * 1000)}</span>}
                      {turn.interrupted && <span>· {t("calls.interrupted")}</span>}
                      {turn.partial && <span>· {t("calls.partial")}</span>}
                      {turn.heard && turn.heard !== turn.text && <span title={turn.heard}>· {t("calls.wordsFixed")}</span>}
                      {turn.ignored && <span title={turn.ignore_reason}>· {t("calls.ignored")}</span>}
                    </div>
                    <FixedText className={clsx(turn.partial && "italic")} text={turn.text} heard={turn.heard} />
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="text-muted">{t("calls.noSpeech")}</p>
        )}
      </div>

      <Modal open={confirm} onClose={() => setConfirm(false)} label={t("common.delete")}>
        <p className="mb-6">{t("calls.deleteConfirm")}</p>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={() => setConfirm(false)}>
            {t("common.cancel")}
          </button>
          <button
            className="btn btn-primary"
            style={{ background: "var(--danger)" }}
            onClick={() => {
              setConfirm(false);
              del.mutate(c.id, { onSuccess: onDeleted, onError: (e) => toast.error(e.message) });
            }}
          >
            {t("common.delete")}
          </button>
        </div>
      </Modal>
    </div>
  );
}

/** Phone calls the AI answered (sent by phone_agent), each with its AI-written note. */
export default function Calls() {
  const t = useT();
  const list = useCalls();
  const items = list.data?.items ?? [];
  const [params] = useSearchParams();
  const [open, setOpen] = useState<number | null>(() => Number(params.get("id")) || null);
  useEffect(() => {
    if (open == null && items.length) setOpen(items[0].id);
  }, [open, items]);

  return (
    <div className="scroll-thin flex-1 overflow-y-auto">
      <div className="mx-auto max-w-6xl px-4 pb-24 pt-10 sm:px-6">
        <h1 className="text-3xl">{t("calls.title")}</h1>
        <p className="mb-6 mt-1 text-muted">{t("calls.subtitle")}</p>
        {list.isLoading ? (
          <div className="space-y-3">
            {[0, 1, 2].map((i) => (
              <div key={i} className="shimmer h-16" />
            ))}
          </div>
        ) : !items.length ? (
          <p className="py-16 text-center text-muted">{t("calls.empty")}</p>
        ) : (
          <div className="grid gap-6 lg:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
            <div className="space-y-1">
              {items.map((c) => (
                <CallRow key={c.id} c={c} active={c.id === open} onOpen={() => setOpen(c.id)} />
              ))}
            </div>
            <div>{open != null && <CallDetail key={open} id={open} onDeleted={() => setOpen(null)} />}</div>
          </div>
        )}
      </div>
    </div>
  );
}
