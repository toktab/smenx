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
}

export interface Call {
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

export function useCalls() {
  return useQuery({
    queryKey: ["calls"],
    queryFn: () => api<{ items: Call[]; total: number; unread: number }>("/calls?page_size=100"),
    // new calls arrive from the phone agent; notes go from pending to done a few seconds later
    refetchInterval: (q) => (q.state.data?.items.some((c) => c.status === "pending" || c.status === "live") ? 3000 : 15000),
  });
}

export function useCall(id: number | null) {
  return useQuery({
    queryKey: ["call", id],
    queryFn: () => api<{ call: Call }>(`/calls/${id}`),
    enabled: id != null,
    refetchInterval: (q) => (q.state.data?.call.status === "pending" || q.state.data?.call.status === "live" ? 3000 : false),
  });
}

function useCallMutation<V>(fn: (v: V) => Promise<{ call?: Call } | unknown>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["calls"] });
      qc.invalidateQueries({ queryKey: ["call"] });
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
export const useDeleteCall = () => useCallMutation((id: number) => api(`/calls/${id}`, { method: "DELETE" }));
