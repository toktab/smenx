import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export type CallCategory = "question" | "appointment" | "callback" | "message" | "complaint" | "other";
export type CallMood = "positive" | "neutral" | "negative" | "angry";

export interface CallNoteBody {
  summary: string;
  category: CallCategory | string;
  client_name?: string;
  callback_number?: string;
  wants?: string;
  wanted_time?: string;
  sentiment: CallMood | string;
  follow_up: boolean;
  follow_up_action?: string;
  key_points: string[];
  empty?: boolean;
  /** Seconds in the recording where the caller said each thing (one per time they said it). */
  moments?: Partial<Record<"name" | "number" | "wants" | "time", number[]>>;
  /** After the call each field is listened to again, three times (backend/app/services/call_verify.py). */
  verify?: CallVerify;
}

export type VerifyFieldKey = "name" | "number" | "wants" | "time";

export interface VerifyListen {
  by: string; // "Scribe" or the Gemini model that listened
  heard?: string; // its words
  value?: string; // the value it heard
  agrees?: boolean; // the same as the call note's value
  error?: string; // this listen did not work
}

export interface VerifyField {
  value: string; // the call note's value that was checked
  percent?: number | null; // listens that agree / listens that worked
  agree?: number;
  listens?: number;
  suggestion?: string; // two or more listens heard this instead
  corrected_from?: string; // the note had this; the listens all heard `value`, so the note was changed
  heard?: VerifyListen[];
  start?: number;
  end?: number;
  spans?: [number, number][]; // the pieces of the recording that were listened to
  error?: string;
}

export interface FieldChecked {
  value: string; // what a person confirmed or typed
  at: string;
  original: string; // the note's value before
}

export interface CallVerify {
  status: "running" | "done";
  done: number;
  total: number;
  fields: Partial<Record<VerifyFieldKey, VerifyField>>;
  checked?: Partial<Record<VerifyFieldKey, FieldChecked>>; // confirmed by a person
}

export interface CallTurn {
  role: "client" | "ai";
  text: string;
  start?: number; // seconds from the start of the recording
  end?: number;
  interrupted?: boolean; // the AI was cut off
  partial?: boolean; // still being said when the call was last saved
  heard?: string; // what speech recognition heard, when the AI fixed misheard words in `text`
  ignored?: boolean; // heard on the line but not said to the AI (TV, background talk): no reply, not in the note
  ignore_reason?: string;
}

/** A moment in the recording where the caller said a phone number (marked by the phone agent). */
export interface CallNumber {
  key: string;
  kind: "phone" | "number";
  start: number; // seconds from the start of the recording
  end: number;
  heard: string; // digits as heard, in the caller's groups ("" = not understood)
  heard_text: string; // the words speech recognition wrote
  digits: number;
  expected: number | null; // digits a Georgian number like this has
  status: "ok" | "incomplete" | "too_long" | "unclear" | "check";
  confidence: number | null; // speech recognition's least sure word, 0..1
  low_confidence: boolean;
  timing: "words" | "segment" | "estimate"; // how exact start/end are
  verified?: string; // the right number, typed or confirmed by a person
  verified_at?: string;
  /** The number heard again from the recording after the call: how many of the listens heard `value`. */
  ai_check?: { value: string; agree: number; listens: number };
}

/** green = sure, yellow = a person should listen, red = not understood or not said, checking = being listened to now. */
export type Level = "green" | "yellow" | "red" | "checking";
export type FactKey = "name" | "wants" | "day" | "time" | "number";
export const FACT_KEYS: FactKey[] = ["name", "wants", "day", "time", "number"];
export interface Fact {
  value: string; // day: 2026-12-28, time: 13:00, number: digits; "" = nothing
  level: Level;
}
/** The five things shown about a call (backend/app/services/call_facts.py). */
export type CallFacts = Record<FactKey, Fact> & { when_text: string };

/** One row of the Clients page. */
export interface Person {
  call_id: number; // the call with the visit shown
  facts: CallFacts;
  level: Level; // the worst of the five
  calls: number[]; // all their calls, newest first
  last_call_at: string | null;
}

export interface Call {
  facts: CallFacts;
  level: Level;
  id: number;
  caller_number: string | null;
  dialed_number: string | null;
  started_at: string | null;
  ended_at: string | null;
  duration_s: number | null;
  status: "live" | "pending" | "done" | "failed";
  error_message: string | null;
  note: CallNoteBody | null;
  note_model: string | null;
  is_read: boolean;
  has_audio: boolean;
  audio_bytes: number | null;
  created_at: string | null;
  updated_at: string | null;
  transcript?: CallTurn[];
  numbers?: CallNumber[];
  callback_digits?: string; // the note's callback number, digits only
  callback_extra?: string; // what the note AI wrote in brackets next to it ("not confirmed")
  numbers_count: number;
  numbers_open: number; // not checked by a person yet
}

export function useCalls(size = 100) {
  return useQuery({
    queryKey: ["calls", size],
    queryFn: () => api<{ items: Call[]; total: number; unread: number }>(`/calls?page_size=${size}`),
    placeholderData: (old) => old,
    // new calls arrive from the phone agent; notes go from pending to done a few seconds later
    refetchInterval: (q) => (q.state.data?.items.some((c) => c.status === "pending" || c.status === "live") ? 3000 : 5000),
  });
}

export function usePeople() {
  return useQuery({
    queryKey: ["people"],
    queryFn: () => api<{ items: Person[] }>("/people"),
    refetchInterval: (q) => (q.state.data?.items.some((p) => p.level === "checking") ? 3000 : 10000),
  });
}

export function useCall(id: number | null) {
  return useQuery({
    queryKey: ["call", id],
    queryFn: () => api<{ call: Call }>(`/calls/${id}`),
    enabled: id != null,
    refetchInterval: (q) => {
      const call = q.state.data?.call;
      if (call?.status === "pending" || call?.status === "live") return 3000;
      if (call?.note?.verify?.status === "running") return 2000; // checking by ear: show each field as it is done
      if (call && FACT_KEYS.some((k) => call.facts[k].level === "checking")) return 3000;
      // the note failed, but the number is still being heard again from the recording
      if (call?.status === "failed" && call.has_audio && call.updated_at) {
        const age = Date.now() - new Date(call.updated_at).getTime();
        if (age > -60_000 && age < 90_000) return 3000;
      }
      // a call that just got its note: the check by ear starts a moment later
      if (call?.status === "done" && call.has_audio && !call.note?.verify && !call.note?.empty && call.updated_at) {
        const age = Date.now() - new Date(call.updated_at).getTime(); // the server's local time, like the browser's
        if (age > -60_000 && age < 120_000) return 3000;
      }
      return false;
    },
  });
}

function useCallMutation<V>(fn: (v: V) => Promise<{ call?: Call } | unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["calls"] });
      qc.invalidateQueries({ queryKey: ["call"] });
      qc.invalidateQueries({ queryKey: ["people"] });
    },
  });
}

export const useMarkCall = () =>
  useCallMutation(({ id, is_read }: { id: number; is_read: boolean }) => api(`/calls/${id}`, { method: "PATCH", json: { is_read } }));
export const useResummarize = () => useCallMutation((id: number) => api(`/calls/${id}/summarize`, { method: "POST", json: {} }));
export const useCheckNumber = () =>
  useCallMutation(({ id, key, verified }: { id: number; key: string; verified: string | null }) =>
    api(`/calls/${id}/numbers/${encodeURIComponent(key)}`, { method: "PATCH", json: { verified } }),
  );
export const useCheckField = () =>
  useCallMutation(({ id, field, value }: { id: number; field: VerifyFieldKey; value: string | null }) =>
    api(`/calls/${id}/fields/${field}`, { method: "PATCH", json: { value } }),
  );
export const useVerifyCall = () => useCallMutation((id: number) => api(`/calls/${id}/verify`, { method: "POST" }));
export const useDeleteCall = () => useCallMutation((id: number) => api(`/calls/${id}`, { method: "DELETE" }));
