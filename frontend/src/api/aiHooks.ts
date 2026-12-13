import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type AiModels, type CheckResult, type Flag, type ModelInfo, type TranslationData } from "./client";

export function useSttModels() {
  return useQuery({ queryKey: ["stt-models"], queryFn: () => api<{ models: ModelInfo[]; default: string }>("/stt/models"), staleTime: Infinity });
}

export function useSttCheck(model: string | null | undefined) {
  return useQuery({
    queryKey: ["stt-check", model],
    queryFn: () => api<CheckResult>(`/stt/check?model=${encodeURIComponent(model!)}`),
    enabled: !!model,
    staleTime: 60_000,
    retry: 0,
  });
}

/** Lists Gemini models with the configured key; the call itself is the online check. */
export function useAiModels() {
  return useQuery({ queryKey: ["ai-models"], queryFn: () => api<AiModels>("/ai/models"), staleTime: 5 * 60_000, retry: 0 });
}

export function useAiCheck(model: string | null | undefined) {
  return useQuery({
    queryKey: ["ai-check", model],
    queryFn: () => api<CheckResult>(`/ai/check?model=${encodeURIComponent(model!)}`),
    enabled: !!model,
    staleTime: 60_000,
    retry: 0,
  });
}

export function useFlags(tid: number | undefined) {
  return useQuery({
    queryKey: ["flags", tid],
    queryFn: () => api<{ flags: Flag[]; checked_at: string | null }>(`/transcripts/${tid}/flags`),
    enabled: !!tid,
  });
}

export function useVerify(tid: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ signal, ...body }: { model?: string | null; reason_lang: string; signal?: AbortSignal }) =>
      api<{ flags: Flag[]; model: string; checked_at: string }>(`/transcripts/${tid}/verify`, { method: "POST", json: { ...body, model: body.model || null }, signal }),
    onSuccess: (r) => qc.setQueryData(["flags", tid], { flags: r.flags, checked_at: r.checked_at }),
  });
}

export function usePatchFlag(tid: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, status }: { id: number; status: Flag["status"] }) => api<Flag>(`/flags/${id}`, { method: "PATCH", json: { status } }),
    onMutate: ({ id, status }) => {
      qc.setQueryData(["flags", tid], (old: { flags: Flag[]; checked_at: string | null } | undefined) =>
        old ? { ...old, flags: old.flags.map((f) => (f.id === id ? { ...f, status } : f)) } : old,
      );
    },
  });
}

export function useTranslation(tid: number | undefined, lang: string, enabled: boolean) {
  return useQuery({
    queryKey: ["translation", tid, lang],
    queryFn: () => api<{ translation: TranslationData | null }>(`/transcripts/${tid}/translation?lang=${lang}`),
    enabled: !!tid && enabled,
  });
}

export function useTranslate(tid: number, lang: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ model, signal }: { model: string | null; signal?: AbortSignal }) =>
      api<{ translation: TranslationData }>(`/transcripts/${tid}/translate`, { method: "POST", json: { lang, model }, signal }),
    onSuccess: (r) => qc.setQueryData(["translation", tid, lang], r),
  });
}

/** Errors from a request the user cancelled should not be shown. */
export const isAborted = (e: unknown) => (e as { code?: string })?.code === "aborted";
