import clsx from "clsx";
import { AlertTriangle, Check, Ear, Loader2, Pause, Phone, PhoneCall, Play, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useCall, useCalls, useDeleteCall, useMarkCall, useResummarize, useVerifyCall, useCheckField, type Call, type FieldChecked, type VerifyField, type VerifyFieldKey } from "../api/callHooks";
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
// soft color only where it matters: happy = green, unhappy = orange
const moodTag: Record<string, string> = {
  positive: "tag-green",
  neutral: "",
  negative: "tag-orange",
  angry: "tag-orange",
};
const catTag: Record<string, string> = { appointment: "tag-blue", callback: "tag-orange", complaint: "tag-red" };

function duration(s: number | null) {
  if (s == null) return "";
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function CategoryChip({ cat }: { cat: string }) {
  const t = useT();
  const key = CATS.includes(cat) ? cat : "other";
  return <span className={clsx("tag", catTag[key])}>{t(`calls.cat.${key}` as TKey)}</span>;
}

function CallRow({ c, active, onOpen }: { c: Call; active: boolean; onOpen: () => void }) {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const n = c.note;
  const number = callbackNumber(c).value;
  return (
    <button
      onClick={onOpen}
      aria-current={active || undefined}
      className={clsx(
        "block w-full border-b border-[var(--row-line)] px-4 py-3 text-left transition-colors",
        active ? "bg-[var(--blue-soft)] shadow-[inset_3px_0_0_var(--blue-edge)]" : "hover:bg-surface-2",
      )}
    >
      <span className="flex items-center gap-2">
        <span className={clsx("min-w-0 flex-1 truncate text-sm", c.is_read ? "font-medium" : "font-bold")}>
          {!c.is_read && <span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-[var(--text)] align-middle" aria-label="new" />}
          {n?.client_name || formatPhone(c.caller_number) || c.caller_number || t("calls.unknownCaller")}
        </span>
        {c.status === "live" && <span className="tag tag-red">● {t("calls.live")}</span>}
        {c.numbers_open > 0 ? (
          <span className="tag tag-red"># {t("calls.numbers.toCheck", { n: c.numbers_open })}</span>
        ) : (
          n?.follow_up && <span className="tag tag-orange">{t("calls.followUp")}</span>
        )}
        <span className="tabular shrink-0 text-xs text-muted">{formatDate(c.started_at ?? c.created_at, lang)}</span>
      </span>
      <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
        {number && <span className="ph text-xs">{number}</span>}
        {n && !n.empty && <CategoryChip cat={n.category} />}
        {c.duration_s != null && <span className="tag tabular">{duration(c.duration_s)}</span>}
      </span>
      <span className="mt-1.5 line-clamp-2 block text-[13px] leading-relaxed text-[var(--text-2)]">
        {c.status === "pending" ? (
          <span className="flex items-center gap-1.5">
            <Loader2 size={13} className="animate-spin" /> {t("calls.pending")}
          </span>
        ) : c.status === "failed" ? (
          <span className="font-semibold text-red">{t("calls.failed")}</span>
        ) : n?.empty ? (
          t("calls.noSpeech")
        ) : (
          n?.summary
        )}
      </span>
    </button>
  );
}

const JUMP_BEFORE_S = 0.3; // start a moment early so the first sound isn't cut

/** How sure we are of a field after listening to it again three times: a percentage, and what each listen heard. */
function EarBadge({ check, running, checked, open, onToggle }: {
  check?: VerifyField;
  running: boolean;
  checked?: FieldChecked;
  open: boolean;
  onToggle: () => void;
}) {
  const t = useT();
  if (checked) {
    return (
      <span className="tag tag-green ml-auto normal-case tracking-normal">
        <Check size={12} /> {t("calls.ear.checkedByYou")}
      </span>
    );
  }
  if (!check) {
    return running ? (
      <span className="ml-auto flex items-center gap-1 text-[11px] font-semibold normal-case tracking-normal text-muted">
        <Loader2 size={11} className="animate-spin" /> {t("calls.ear.checking")}
      </span>
    ) : null;
  }
  if (check.error || check.percent == null) {
    return (
      <span className="tag tag-red ml-auto normal-case tracking-normal" title={check.error}>
        <Ear size={12} /> {t("calls.ear.notChecked")}
      </span>
    );
  }
  const pct = check.percent;
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      className={clsx("tag ml-auto tabular normal-case tracking-normal", pct >= 90 ? "tag-green" : pct >= 50 ? "tag-orange" : "tag-red")}
      title={t("calls.ear.hint", { agree: check.agree ?? 0, listens: check.listens ?? 0 })}
    >
      <Ear size={12} /> {pct}%
    </button>
  );
}

function Heard({ check }: { check: VerifyField }) {
  const t = useT();
  return (
    <div className="mt-2 rounded-md bg-[var(--bg)] px-2.5 py-2 text-[12px] text-[var(--text-2)]">
      <div className="mb-1 font-semibold">{t("calls.ear.title", { agree: check.agree ?? 0, listens: check.listens ?? 0 })}</div>
      <ul className="space-y-0.5">
        {(check.heard ?? []).map((h, i) => (
          <li key={i} className="flex gap-1.5">
            <span className={clsx("shrink-0 font-bold", h.error ? "text-muted" : h.agrees ? "text-green" : "text-red")}>
              {h.error ? "–" : h.agrees ? "✓" : "✗"}
            </span>
            <span className="min-w-0">
              <span className="text-muted">{t("calls.ear.listen", { n: i + 1 })}:</span>{" "}
              {h.error ? <i className="text-muted">{t("calls.ear.failed")}</i> : h.value || h.heard || <i className="text-muted">{t("calls.ear.nothing")}</i>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Field({
  label,
  value,
  extra,
  moments,
  player,
  phone,
  check,
  checking,
  field,
  callId,
  checked,
}: {
  label: string;
  value?: string;
  extra?: string;
  moments?: number[];
  player?: CallPlayerState;
  phone?: boolean;
  check?: VerifyField;
  checking?: boolean;
  field?: VerifyFieldKey;
  callId?: number;
  checked?: FieldChecked;
}) {
  const t = useT();
  const save = useCheckField();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  if (!value) return null;
  const spans = player?.hasAudio ? check?.spans ?? [] : [];
  const jumps = player?.hasAudio && !spans.length ? moments ?? [] : [];
  const unsure = !checked && !!check && (check.error != null || check.percent == null || check.percent < 90);
  const send = (v: string | null) =>
    field &&
    callId != null &&
    save.mutate(
      { id: callId, field, value: v },
      { onSuccess: () => setEditing(false), onError: (e) => toast.error(e.message) },
    );
  return (
    <div className={clsx("bg-surface px-3.5 py-3", unsure && check?.percent != null && check.percent < 50 && "bg-[var(--red-soft)]")}>
      <div className="lbl flex flex-wrap items-center gap-2">
        {label}
        <EarBadge check={check} running={!!checking} checked={checked} open={open} onToggle={() => setOpen((o) => !o)} />
      </div>
      <div className="mt-1 text-[15px] font-semibold">
        {phone ? <span className="ph text-sm">{value}</span> : value}
        {extra && !checked && <span className="ml-1.5 text-xs font-normal text-muted">({extra})</span>}
      </div>
      {check?.corrected_from && !checked && (
        <div className="mt-0.5 text-[12px] text-muted">
          {t("calls.ear.correctedFrom")} <s>{phone ? formatPhone(check.corrected_from) || check.corrected_from : check.corrected_from}</s>
        </div>
      )}
      {check?.suggestion && !checked && (
        <div className="mt-1 text-[12px] font-semibold text-orange">
          {t("calls.ear.maybe")} {phone ? formatPhone(check.suggestion) || check.suggestion : check.suggestion}
        </div>
      )}
      {(spans.length > 0 || jumps.length > 0) && (
        <div className="mt-1.5 flex flex-wrap gap-x-2 gap-y-1">
          {spans.map(([a, b], i) => {
            const key = `field-${field}-${i}`;
            const on = player!.snippet === key && player!.playing;
            return (
              <button
                key={key}
                type="button"
                className={clsx("btn h-8 px-2.5 text-[13px] tabular", on && "border-blue text-blue")}
                title={t("calls.ear.listenHint")}
                onClick={() => player!.playRange(key, a, b)}
              >
                {on ? <Pause size={13} /> : <Play size={13} />} {formatTime(a * 1000)}
              </button>
            );
          })}
          {jumps.map((at, i) => (
            <button
              key={i}
              type="button"
              className="tabular text-xs font-semibold text-blue hover:underline"
              title={`${t("calls.jumpHint")} · ${formatTime(at * 1000)}`}
              aria-label={`${t("calls.jump")} ${formatTime(at * 1000)}`}
              onClick={() => player!.seek(Math.max(0, at - JUMP_BEFORE_S), true)}
            >
              ▸ {formatTime(at * 1000)}
            </button>
          ))}
        </div>
      )}
      {(open || unsure) && check && !check.error && <Heard check={check} />}
      {field && callId != null && (unsure || editing || checked) && (
        <div className="mt-2">
          {checked && !editing ? (
            <div className="flex flex-wrap items-center gap-2 text-[12px] text-muted">
              {checked.original && checked.original !== checked.value && (
                <span>
                  {t("calls.ear.was")} <s>{checked.original}</s>
                </span>
              )}
              <button type="button" className="font-semibold text-blue hover:underline" onClick={() => send(null)}>
                {t("calls.ear.undo")}
              </button>
            </div>
          ) : editing ? (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (draft.trim()) send(draft.trim());
              }}
            >
              <input
                autoFocus
                className="input h-8 min-w-0 flex-1 text-sm"
                value={draft}
                inputMode={phone ? "tel" : undefined}
                onChange={(e) => setDraft(e.target.value)}
                placeholder={t("calls.ear.typeRight")}
              />
              <button className="btn h-8 px-2.5 text-[13px]" disabled={save.isPending || !draft.trim()}>
                {t("common.save")}
              </button>
              <button type="button" className="btn h-8 px-2.5 text-[13px]" onClick={() => setEditing(false)}>
                ✕
              </button>
            </form>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[12px] font-semibold text-red">{t("calls.ear.pleaseCheck")}</span>
              <button className="btn h-8 px-2.5 text-[13px]" disabled={save.isPending} onClick={() => send(value)}>
                <Check size={13} /> {t("calls.ear.correct")}
              </button>
              <button
                className="btn h-8 px-2.5 text-[13px]"
                onClick={() => {
                  setDraft(check?.suggestion || value);
                  setEditing(true);
                }}
              >
                {t("calls.ear.fix")}
              </button>
            </div>
          )}
        </div>
      )}
      {field && callId != null && !unsure && !checked && !editing && check && (
        <button
          type="button"
          className="mt-1 text-[11px] font-semibold text-muted hover:text-blue hover:underline"
          onClick={() => {
            setDraft(value);
            setEditing(true);
          }}
        >
          {t("calls.ear.fix")}
        </button>
      )}
    </div>
  );
}

function ear(c: Call, key: VerifyFieldKey) {
  const v = c.note?.verify;
  return { check: v?.fields?.[key], checking: v?.status === "running", checked: v?.checked?.[key], field: key, callId: c.id };
}

/** The callback number in 5XX XX XX XX form: a number a person checked, else the note's, else the caller ID. */
function callbackNumber(c: Call): { value?: string; extra?: string } {
  const mine = c.note?.verify?.checked?.number?.value;
  if (mine) return { value: formatPhone(mine) || mine };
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
  const verify = useVerifyCall();
  const del = useDeleteCall();
  const [confirm, setConfirm] = useState(false);
  const c = q.data?.call;
  if (!c) return <div className="shimmer m-6 h-64" />;
  return <CallDetailBody c={c} onDeleted={onDeleted} mark={mark} redo={redo} verify={verify} del={del} confirm={confirm} setConfirm={setConfirm} lang={lang} />;
}

function CallDetailBody({
  c,
  onDeleted,
  mark,
  redo,
  verify,
  del,
  confirm,
  setConfirm,
  lang,
}: {
  c: Call;
  onDeleted: () => void;
  mark: ReturnType<typeof useMarkCall>;
  redo: ReturnType<typeof useResummarize>;
  verify: ReturnType<typeof useVerifyCall>;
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
  const cb = callbackNumber(c);
  const dial = (c.numbers?.find((x) => x.verified)?.verified || c.callback_digits || c.caller_number || "").replace(/[^\d+]/g, "");
  const fields = n && !n.empty ? [n.client_name, cb.value, n.wants, n.wanted_time].filter(Boolean).length : 0;
  return (
    <div className="xl:grid xl:h-full xl:min-h-0 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="scroll-thin space-y-5 px-4 py-5 sm:px-7 xl:overflow-y-auto">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="mr-1 text-2xl">{n?.client_name || formatPhone(c.caller_number) || c.caller_number || t("calls.unknownCaller")}</h2>
            {c.status === "live" && <span className="tag tag-red">● {t("calls.live")}</span>}
            {n?.follow_up && (
              <span className="tag tag-orange">
                <PhoneCall size={12} /> {t("calls.followUp")}
              </span>
            )}
            {n && !n.empty && <CategoryChip cat={n.category} />}
            {mood && <span className={clsx("tag", moodTag[mood])}>{t(`calls.mood.${mood}` as TKey)}</span>}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
            {formatPhone(c.caller_number) && (
              <span className="ph text-[15px]">
                <Phone size={13} /> {formatPhone(c.caller_number)}
              </span>
            )}
            <span>{formatDate(c.started_at ?? c.created_at, lang)}</span>
            {c.duration_s != null && (
              <>
                <span>·</span>
                <span className="tabular">{duration(c.duration_s)}</span>
              </>
            )}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {dial && (
            <a className="btn btn-call" href={`tel:${dial}`}>
              <Phone size={15} /> {t("calls.callNow")}
            </a>
          )}
          {c.has_audio && n && !n.empty && (
            <button
              className="btn"
              disabled={verify.isPending || n.verify?.status === "running"}
              onClick={() => verify.mutate(c.id, { onError: (e) => toast.error(e.message) })}
              title={t("calls.ear.againHint")}
            >
              <Ear size={15} className={clsx(n.verify?.status === "running" && "animate-pulse")} />
              {n.verify?.status === "running"
                ? t("calls.ear.progress", { done: n.verify.done, total: n.verify.total })
                : t("calls.ear.again")}
            </button>
          )}
          <button className="btn" onClick={() => mark.mutate({ id: c.id, is_read: !c.is_read })}>
            <Check size={16} /> {c.is_read ? t("calls.markUnread") : t("calls.markRead")}
          </button>
          <button className="btn ml-auto" onClick={() => setConfirm(true)}>
            <Trash2 size={15} /> {t("common.delete")}
          </button>
        </div>

        {c.status === "pending" && (
          <div className="flex items-center gap-2 text-muted">
            <Loader2 size={16} className="animate-spin" /> {t("calls.pending")}
          </div>
        )}
        {c.status === "failed" && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-[var(--red-line)] bg-[var(--red-soft)] px-4 py-3 text-sm font-semibold text-red">
            <AlertTriangle size={16} /> <span className="mr-auto">{t("calls.failed")}: {c.error_message}</span>
            <button className="btn" disabled={redo.isPending} onClick={() => redo.mutate(c.id, { onError: (e) => toast.error(e.message) })}>
              <RefreshCw size={15} className={clsx(redo.isPending && "animate-spin")} /> {t("calls.retry")}
            </button>
          </div>
        )}

        {n && !n.empty && (
          <>
            {n.follow_up_action && (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-[var(--orange-line)] bg-[var(--orange-soft)] px-4 py-3.5">
                <div className="lbl text-orange">{t("calls.action")}</div>
                <div className="min-w-0 flex-1 text-[15px] font-semibold">{n.follow_up_action}</div>
              </div>
            )}
            <div>
              <div className="lbl mb-2">{t("calls.summary")}</div>
              <p className="text-base leading-relaxed">{n.summary}</p>
            </div>
            {fields > 0 && (
              <div className="grid gap-px overflow-hidden rounded-lg border border-line bg-[var(--border)] sm:grid-cols-2">
                <Field label={t("calls.client")} value={n.client_name} moments={n.moments?.name} player={player} {...ear(c, "name")} />
                <Field label={t("calls.callback")} {...cb} moments={numberMoments(c)} player={player} phone={!!cb.value && /\d/.test(cb.value)} {...ear(c, "number")} />
                <Field label={t("calls.wants")} value={n.wants} moments={n.moments?.wants} player={player} {...ear(c, "wants")} />
                <Field label={t("calls.when")} value={n.wanted_time} moments={n.moments?.time} player={player} {...ear(c, "time")} />
                {fields % 2 === 1 && <div className="hidden bg-surface sm:block" />}
              </div>
            )}
          </>
        )}

        <NumberMoments c={c} p={player} />

        {n && !n.empty && n.key_points?.length > 0 && (
          <div>
            <div className="lbl mb-2">{t("calls.keyPoints")}</div>
            <ul className="list-disc space-y-1 pl-5 text-sm leading-relaxed">
              {n.key_points.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          </div>
        )}
        {n && c.status === "done" && (
          <div className="flex items-center gap-4 border-t border-line pt-2.5 text-xs text-muted">
            <span>{c.note_model}</span>
            <button className="btn btn-ghost ml-auto h-7 text-xs" disabled={redo.isPending} onClick={() => redo.mutate(c.id, { onError: (e) => toast.error(e.message) })}>
              <RefreshCw size={13} className={clsx(redo.isPending && "animate-spin")} /> {t("calls.retry")}
            </button>
          </div>
        )}
      </div>

      <section className="flex flex-col border-t border-line bg-surface-2 xl:min-h-0 xl:border-l xl:border-t-0" aria-label={t("calls.conversation")}>
        <div className="sticky top-0 z-10 space-y-2 border-b border-line bg-[var(--bg)] px-4 py-3.5 sm:px-5">
          <div className="lbl">{t("calls.conversation")}</div>
          <CallPlayerBar p={player} />
          {player.hasAudio && turns.some((x) => x.start != null) && <p className="text-xs text-muted">{t("calls.clickToJump")}</p>}
        </div>
        <div className="scroll-thin space-y-1 px-3 py-3 sm:px-4 xl:flex-1 xl:overflow-y-auto">
          {turns.length ? (
            turns.map((turn, i) => {
              const canJump = player.hasAudio && turn.start != null;
              const muted = turn.role === "ai" ? !player.hearAi : !player.hearClient;
              return (
                <div
                  key={i}
                  ref={(el) => {
                    turnRefs.current[i] = el;
                  }}
                  role={canJump ? "button" : undefined}
                  tabIndex={canJump ? 0 : undefined}
                  onClick={canJump ? () => player.seek(turn.start!, true) : undefined}
                  onKeyDown={canJump ? (e) => e.key === "Enter" && player.seek(turn.start!, true) : undefined}
                  className={clsx(
                    "flex gap-2.5 rounded-md px-1.5 py-1.5 transition-colors",
                    canJump && "cursor-pointer hover:bg-[var(--surface-3)]",
                    i === current && "bg-[var(--blue-soft)]",
                    (muted || turn.ignored) && "opacity-55",
                  )}
                >
                  <span className="tabular w-9 shrink-0 pt-0.5 text-[11px] text-muted">{turn.start != null ? formatTime(turn.start * 1000) : ""}</span>
                  <div
                    className={clsx(
                      "min-w-0 flex-1 border-l-2 pl-2.5",
                      turn.ignored ? "border-dashed border-[var(--border-strong)]" : turn.role === "ai" ? "border-[var(--border-strong)]" : "border-[var(--blue-edge)]",
                    )}
                  >
                    <div className="flex flex-wrap items-center gap-x-2 text-[11px] font-bold tracking-wide text-muted">
                      <span className={turn.role === "client" ? "text-blue" : undefined}>{turn.role === "ai" ? t("calls.roleAi") : t("calls.roleClient")}</span>
                      {turn.interrupted && <span className="font-medium">· {t("calls.interrupted")}</span>}
                      {turn.partial && <span className="font-medium">· {t("calls.partial")}</span>}
                      {turn.heard && turn.heard !== turn.text && <span className="font-medium" title={turn.heard}>· {t("calls.wordsFixed")}</span>}
                      {turn.ignored && <span className="font-medium" title={turn.ignore_reason}>· {t("calls.ignored")}</span>}
                    </div>
                    <FixedText className={clsx("text-sm leading-relaxed", turn.partial && "italic")} text={turn.text} heard={turn.heard} />
                  </div>
                </div>
              );
            })
          ) : (
            <p className="px-2 text-muted">{t("calls.noSpeech")}</p>
          )}
        </div>
      </section>

      <Modal open={confirm} onClose={() => setConfirm(false)} label={t("common.delete")}>
        <p className="mb-6">{t("calls.deleteConfirm")}</p>
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={() => setConfirm(false)}>
            {t("common.cancel")}
          </button>
          <button
            className="btn btn-primary"
            style={{ background: "var(--record)", color: "#fff" }}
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

type Filter = "all" | "followUp" | "unread";

/** Phone calls the AI answered (sent by phone_agent), each with its AI-written note. */
export default function Calls() {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const list = useCalls();
  const all = list.data?.items ?? [];
  const [filter, setFilter] = useState<Filter>("all");
  const isFollowUp = (c: Call) => !!c.note?.follow_up || c.numbers_open > 0;
  const items = filter === "followUp" ? all.filter(isFollowUp) : filter === "unread" ? all.filter((c) => !c.is_read) : all;
  const [params] = useSearchParams();
  const [open, setOpen] = useState<number | null>(() => Number(params.get("id")) || null);
  useEffect(() => {
    if (open == null && all.length) setOpen(all[0].id);
  }, [open, all]);

  const today = new Date().toDateString();
  const todayCount = all.filter((c) => new Date(c.started_at ?? c.created_at ?? 0).toDateString() === today).length;
  const followUps = all.filter((c) => c.note?.follow_up).length;
  const numbersOpen = all.reduce((sum, c) => sum + (c.numbers_open || 0), 0);
  const unread = list.data?.unread ?? all.filter((c) => !c.is_read).length;
  const kpis = [
    { label: t("calls.kpi.today"), value: todayCount, cls: "" },
    { label: t("calls.followUp"), value: followUps, cls: followUps ? "text-orange" : "" },
    { label: t("calls.kpi.numbers"), value: numbersOpen, cls: numbersOpen ? "text-red" : "" },
    { label: t("calls.kpi.unread"), value: unread, cls: "" },
    { label: t("calls.kpi.total"), value: list.data?.total ?? all.length, cls: "" },
  ];
  const tabs: { id: Filter; label: string; n: number }[] = [
    { id: "all", label: t("lib.all"), n: all.length },
    { id: "followUp", label: t("calls.followUp"), n: all.filter(isFollowUp).length },
    { id: "unread", label: t("calls.kpi.unread"), n: unread },
  ];

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:overflow-hidden">
      <div className="pagebar shrink-0">
        <div className="min-w-[220px] border-r border-line px-4 py-3.5 sm:px-6">
          <h1 className="text-xl">{t("calls.title")}</h1>
          <div className="mt-0.5 text-xs text-muted">{new Date().toLocaleDateString(lang === "ka" ? "ka-GE" : "en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</div>
        </div>
        {kpis.map((k) => (
          <div key={k.label} className="kpi">
            <div className="lbl">{k.label}</div>
            <div className={clsx("kpi-value mt-1", k.cls)}>{k.value}</div>
          </div>
        ))}
      </div>
      {list.isLoading ? (
        <div className="space-y-3 p-6">
          {[0, 1, 2].map((i) => (
            <div key={i} className="shimmer h-16" />
          ))}
        </div>
      ) : !all.length ? (
        <p className="px-6 py-16 text-center text-muted">{t("calls.empty")}</p>
      ) : (
        <div className="flex-1 lg:grid lg:min-h-0 lg:grid-cols-[340px_minmax(0,1fr)]">
          <section className="flex flex-col border-b border-line lg:min-h-0 lg:border-b-0 lg:border-r" aria-label={t("calls.title")}>
            <div className="flex shrink-0 gap-5 border-b border-line px-4">
              {tabs.map((x) => (
                <button key={x.id} type="button" className={clsx("tab", filter === x.id && "on")} onClick={() => setFilter(x.id)}>
                  {x.label} · <span className="tabular">{x.n}</span>
                </button>
              ))}
            </div>
            <div className="scroll-thin max-h-[50vh] overflow-y-auto lg:max-h-none lg:flex-1">
              {items.length ? (
                items.map((c) => <CallRow key={c.id} c={c} active={c.id === open} onOpen={() => setOpen(c.id)} />)
              ) : (
                <p className="px-4 py-10 text-center text-sm text-muted">{t("lib.noResults")}</p>
              )}
            </div>
          </section>
          <div className="lg:min-h-0 lg:overflow-y-auto xl:overflow-hidden">{open != null && <CallDetail key={open} id={open} onDeleted={() => setOpen(null)} />}</div>
        </div>
      )}
    </div>
  );
}
