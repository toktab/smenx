import clsx from "clsx";
import { ArrowLeft, Check, Loader2, Pause, Pencil, Phone, Play, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { FACT_KEYS, useCall, useCheckField, useMarkCall, useResummarize, type Call, type FactKey, type VerifyFieldKey } from "../api/callHooks";
import { CallDetails } from "../components/calls/CallDetails";
import { CallPlayerBar, useCallPlayer, type CallPlayerState } from "../components/calls/CallPlayer";
import { LevelMark } from "../components/calls/Level";
import { toast } from "../components/ui/Toasts";
import { useT } from "../i18n";
import { formatPhone, formatTime } from "../lib/format";
import { calledText, dayText } from "../lib/when";
import { useSettings, type Lang } from "../stores/settingsStore";

/** The day and the hour are said together, so they are checked together. */
const FIELD: Record<FactKey, VerifyFieldKey> = { name: "name", wants: "wants", day: "time", time: "time", number: "number" };
const LINE_S = 5; // how much is played from a moment whose end is not known

function factText(c: Call, k: FactKey, lang: Lang): string {
  const v = c.facts[k].value;
  if (k === "day") return dayText(v, lang, true) || (c.facts.time.value ? "" : c.facts.when_text);
  if (k === "number") return formatPhone(v);
  return v;
}

/** The pieces of the recording where the caller said it. */
function pieces(c: Call, k: FactKey): [number, number][] {
  const field = FIELD[k];
  const spans = c.note?.verify?.fields?.[field]?.spans;
  if (spans?.length) return spans;
  const marked = field === "number" ? (c.numbers ?? []).filter((n) => n.kind === "phone").map((n): [number, number] => [n.start, n.end]) : [];
  return marked.length ? marked : (c.note?.moments?.[field] ?? []).map((at): [number, number] => [at, at + LINE_S]);
}

function FactRow({ c, k, p }: { c: Call; k: FactKey; p: CallPlayerState }) {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const save = useCheckField();
  const [draft, setDraft] = useState<string | null>(null); // null = not being typed
  const { value, level } = c.facts[k];
  const text = factText(c, k, lang);
  const unsure = level === "yellow" || level === "red";
  // what the caller said about the day and hour, when the date next to it is not the whole story
  const words = k === "day" && c.facts.when_text !== text && (!value || !c.facts.time.value || level !== "green") ? c.facts.when_text : "";
  const canEdit = c.status === "done" || c.status === "failed";

  const send = (v: string) => save.mutate({ id: c.id, field: FIELD[k], value: v }, { onSuccess: () => setDraft(null), onError: (e) => toast.error(e.message) });
  /** The day and the time are one value on the server: the other half goes along. */
  const typed = (v: string) => (k === "day" ? `${v} ${c.facts.time.value}`.trim() : k === "time" ? `${c.facts.day.value} ${v}`.trim() : v);
  const confirm = () => send(k === "day" || k === "time" ? c.facts.when_text : value);

  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 border-b border-[var(--row-line)] py-4 md:grid-cols-[110px_minmax(0,1fr)_auto_150px]">
      <div className="text-sm text-muted">{t(`fact.${k}`)}</div>
      <LevelMark level={level} className="justify-self-end md:order-last md:justify-self-start" />
      {/* on a phone the play buttons stand to the right of the value; while typing the field takes the whole line */}
      <div className={clsx("min-w-0 md:col-span-1", draft !== null && "col-span-2")}>
        {draft !== null ? (
          <form
            className="flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (draft.trim()) send(typed(draft.trim()));
            }}
          >
            <input
              autoFocus
              className="input h-10 min-w-0 flex-1 text-base md:max-w-sm"
              type={k === "day" ? "date" : k === "time" ? "time" : k === "number" ? "tel" : "text"}
              value={draft}
              aria-label={t(`fact.${k}`)}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && setDraft(null)}
            />
            <button className="btn btn-primary h-10" disabled={!draft.trim() || save.isPending}>
              {t("common.save")}
            </button>
            <button type="button" className="btn h-10" onClick={() => setDraft(null)}>
              {t("common.cancel")}
            </button>
          </form>
        ) : (
          <span className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <span className={clsx("text-lg font-semibold", !text && "text-muted")}>{text || "—"}</span>
            {words && <span className="text-sm text-muted">„{words}“</span>}
            {canEdit && unsure && text && (
              <button type="button" className="btn h-8 px-2.5 text-[13px]" disabled={save.isPending} onClick={confirm}>
                <Check size={14} /> {t("calls.ear.correct")}
              </button>
            )}
            {canEdit && (
              <button
                type="button"
                className={clsx("btn h-8 px-2.5 text-[13px]", !unsure && "btn-ghost text-muted")}
                onClick={() => setDraft(k === "number" ? formatPhone(value) : value)}
                aria-label={`${t("calls.ear.fix")}: ${t(`fact.${k}`)}`}
                title={t("calls.ear.fix")}
              >
                <Pencil size={14} /> {unsure && <span className={clsx(text && "hidden sm:inline")}>{t("calls.ear.fix")}</span>}
              </button>
            )}
          </span>
        )}
      </div>
      <div className={clsx("flex flex-col items-end gap-2 md:col-span-1 md:flex-row md:flex-wrap", draft !== null && "col-span-2")}>
        {p.hasAudio &&
          pieces(c, k).map(([a, b], i) => {
            const key = `${k}-${i}`;
            const on = p.snippet === key && p.playing;
            return (
              <button key={key} type="button" className={clsx("btn tabular h-9 px-3", on && "border-blue text-blue")} title={t("calls.ear.listenHint")} onClick={() => p.playRange(key, a, b)}>
                {on ? <Pause size={14} /> : <Play size={14} />} {formatTime(a * 1000)}
              </button>
            );
          })}
      </div>
    </div>
  );
}

function Simple({ c }: { c: Call }) {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const p = useCallPlayer(c);
  const redo = useResummarize();
  return (
    <div className="lg:grid lg:min-h-full lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="px-4 py-5 sm:px-6">
        <CallPlayerBar p={p} simple />
        {(c.status === "live" || c.status === "pending") && (
          <p className="mt-4 flex items-center gap-2 text-muted">
            <Loader2 size={15} className="animate-spin" /> {t(c.status === "live" ? "calls.live" : "calls.pending")}
          </p>
        )}
        {c.status === "failed" && (
          <p className="mt-4 flex flex-wrap items-center gap-3 font-semibold text-red">
            {t("calls.failed")}
            <button className="btn" disabled={redo.isPending} onClick={() => redo.mutate(c.id, { onError: (e) => toast.error(e.message) })}>
              <RefreshCw size={15} /> {t("calls.retry")}
            </button>
          </p>
        )}
        {c.note?.empty && <p className="mt-4 text-muted">{t("calls.noSpeech")}</p>}
        <div className="mt-3">
          {FACT_KEYS.map((k) => (
            <FactRow key={k} c={c} k={k} p={p} />
          ))}
        </div>
      </div>
      <aside className="border-t border-line bg-surface-2 px-4 py-6 sm:px-6 lg:border-l lg:border-t-0" aria-label={t("calls.summaryShort")}>
        <dl className="m-0 space-y-4 lg:sticky lg:top-6">
          {FACT_KEYS.map((k) => (
            <div key={k}>
              <dt className="text-[13px] text-muted">{t(`fact.${k}`)}</dt>
              <dd className="m-0 mt-0.5 break-words text-base font-semibold">{factText(c, k, lang) || "—"}</dd>
            </div>
          ))}
        </dl>
      </aside>
    </div>
  );
}

/** One call: listen to it, and the five things that matter. Everything else is behind "Show everything". */
export default function CallPage() {
  const t = useT();
  const lang = useSettings((s) => s.language);
  const id = Number(useParams().id) || null;
  const q = useCall(id);
  const mark = useMarkCall();
  const navigate = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/calls";
  const [params, setParams] = useSearchParams();
  const everything = params.has("all");
  const c = q.data?.call;

  // opening a call marks it as seen (once: "Mark as new" in the full view stays)
  useEffect(() => {
    if (c && !c.is_read && c.status !== "pending" && c.status !== "live") mark.mutate({ id: c.id, is_read: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c?.id, c?.status]);

  const dial = c?.facts.number.value;
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-4 py-3 sm:px-6">
        <Link to={from} className="btn btn-icon" aria-label={t("calls.back")} title={t("calls.back")}>
          <ArrowLeft size={17} />
        </Link>
        <div className="mr-auto min-w-0">
          <h1 className="truncate text-xl">{c ? c.facts.name.value || formatPhone(dial) || t("calls.unknownCaller") : q.isError ? t("common.notFound") : "…"}</h1>
          {c && (
            <div className="tabular text-[13px] text-muted">
              {t("calls.called")}: {calledText(c, lang)}
            </div>
          )}
        </div>
        {c && dial && (
          <a className="btn btn-call" href={`tel:${dial.length === 12 ? "+" : ""}${dial}`}>
            <Phone size={15} /> {t("calls.callNow")}
          </a>
        )}
        {c && (
          <button className="btn" aria-pressed={everything} onClick={() => setParams(everything ? {} : { all: "1" }, { replace: true, state: { from } })}>
            {t(everything ? "calls.showLess" : "calls.showAll")}
          </button>
        )}
      </div>
      <div className={clsx("scroll-thin min-h-0 flex-1 overflow-y-auto", everything && "xl:overflow-hidden")}>
        {c ? everything ? <CallDetails c={c} onDeleted={() => navigate(from)} /> : <Simple key={c.id} c={c} /> : q.isLoading ? <div className="shimmer m-6 h-64" /> : null}
      </div>
    </div>
  );
}
