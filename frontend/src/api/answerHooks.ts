import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export interface AnswererProfile {
  business: string;
  greeting: string;
  closing: string;
  voice: string | null;
}
export interface AnswerTurn {
  speaker: string | null;
  start_ms: number;
  end_ms: number;
  source: string;
  reply: string;
}
export interface Answers {
  model_id: string;
  greeting: string;
  closing: string;
  turns: AnswerTurn[];
  outdated: boolean;
  updated_at: string;
}

export function useProfile() {
  return useQuery({ queryKey: ["answerer-profile"], queryFn: () => api<AnswererProfile>("/answerer/profile") });
}

export function useSaveProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (p: AnswererProfile) => api<AnswererProfile>("/answerer/profile", { method: "PUT", json: p }),
    onSuccess: (p) => {
      qc.setQueryData(["answerer-profile"], p);
      qc.invalidateQueries({ queryKey: ["answers"] }); // "outdated" flags change
    },
  });
}

export function useVoices(enabled: boolean) {
  return useQuery({
    queryKey: ["tts-voices"],
    queryFn: () => api<{ voices: { id: string; name: string }[]; default: string }>("/tts/voices"),
    enabled,
    staleTime: Infinity,
    retry: 0,
  });
}

export function useAnswers(tid: number | undefined) {
  return useQuery({
    queryKey: ["answers", tid],
    queryFn: () => api<{ answers: Answers | null }>(`/transcripts/${tid}/answers`),
    enabled: !!tid,
  });
}

export function useMakeAnswers(tid: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ model, signal }: { model: string | null; signal?: AbortSignal }) =>
      api<{ answers: Answers }>(`/transcripts/${tid}/answers`, { method: "POST", json: { model }, signal }),
    onSuccess: (r) => qc.setQueryData(["answers", tid], r),
  });
}

const ttsCache = new Map<string, string>();

/** Spoken version of an AI reply (object URL; cached for this page and on the server). */
export async function ttsUrl(text: string): Promise<string> {
  const hit = ttsCache.get(text);
  if (hit) return hit;
  const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
  if (!r.ok) {
    let msg = `TTS error ${r.status}`;
    try {
      msg = (await r.json()).error?.message ?? msg;
    } catch {
      /* not json */
    }
    throw new Error(msg);
  }
  const url = URL.createObjectURL(await r.blob());
  ttsCache.set(text, url);
  return url;
}

export function clearTtsCache() {
  ttsCache.forEach((u) => URL.revokeObjectURL(u));
  ttsCache.clear();
}

/** Noise filter for the phone agent's incoming audio (wind, street, fan). Read by the agent at the start of each call. */
export type NoiseMode = "off" | "on" | "auto";
export interface NoiseSetting {
  mode: NoiseMode;
  krisp: boolean;
}

export function useNoiseSetting() {
  return useQuery({ queryKey: ["answerer-noise"], queryFn: () => api<NoiseSetting>("/answerer/noise") });
}

export function useSaveNoiseSetting() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (n: NoiseSetting) => api<NoiseSetting>("/answerer/noise", { method: "PUT", json: n }),
    onMutate: (n) => qc.setQueryData(["answerer-noise"], n),
    onSuccess: (n) => qc.setQueryData(["answerer-noise"], n),
    onError: () => qc.invalidateQueries({ queryKey: ["answerer-noise"] }),
  });
}
