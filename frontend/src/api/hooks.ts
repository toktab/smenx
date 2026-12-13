import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Health, type Recording, type Speaker, type TranscriptData } from "./client";

export interface RecordingList {
  items: Recording[];
  total: number;
}

export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health"), refetchInterval: 30_000, retry: 0 });
}

export function useServerSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => api<Record<string, any>>("/settings"),
    retry: 1,
  });
}

export function useRecordings(params: { search?: string; status?: string; page?: number; page_size?: number }) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && q.set(k, String(v)));
  return useQuery({
    queryKey: ["recordings", params],
    queryFn: () => api<RecordingList>(`/recordings?${q}`),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some((r) => r.status === "transcribing") ? 3000 : false),
  });
}

export function useRecording(id: string | undefined) {
  return useQuery({
    queryKey: ["recording", id],
    queryFn: () => api<Recording>(`/recordings/${id}`),
    enabled: !!id,
    retry: (n, err: any) => err?.status !== 404 && n < 2,
    // poll every 2 s while transcribing (APP_SPEC 4.1)
    refetchInterval: (query) => (query.state.data?.status === "transcribing" || query.state.data?.status === "uploaded" ? 2000 : false),
  });
}

export function useTranscript(id: string | undefined, activeTid: number | undefined) {
  return useQuery({
    queryKey: ["transcript", id, activeTid],
    queryFn: () => api<TranscriptData>(`/recordings/${id}/transcript`),
    enabled: !!id && !!activeTid,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
}

export function useRename() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => api<Recording>(`/recordings/${id}`, { method: "PATCH", json: { title } }),
    onSuccess: (rec) => {
      qc.setQueryData(["recording", rec.id], (old: Recording | undefined) => (old ? { ...old, title: rec.title } : old));
      qc.invalidateQueries({ queryKey: ["recordings"] });
    },
  });
}

export function useDelete() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/recordings/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["recordings"] }),
  });
}

export function useRetranscribe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, model_id }: { id: string; model_id?: string }) =>
      api<Recording>(`/recordings/${id}/transcribe`, { method: "POST", json: model_id ? { model_id } : {} }),
    onSuccess: (rec) => {
      qc.setQueryData(["recording", rec.id], (old: Recording | undefined) => ({ ...(old ?? rec), ...rec, versions: old?.versions ?? rec.versions }));
      qc.invalidateQueries({ queryKey: ["recordings"] });
    },
  });
}

export function useActivateVersion() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, version }: { id: string; version: number }) => api<Recording>(`/recordings/${id}/activate/${version}`, { method: "POST" }),
    onSuccess: (rec) => qc.setQueryData(["recording", rec.id], rec),
  });
}

export function usePatchSpeaker(recordingId: string, tid: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sid, display_name, color }: { sid: number; display_name?: string; color?: string }) =>
      api<Speaker>(`/transcripts/${tid}/speakers/${sid}`, { method: "PATCH", json: { display_name, color } }),
    onSuccess: (sp) =>
      qc.setQueryData(["transcript", recordingId, tid], (old: TranscriptData | undefined) =>
        old ? { ...old, speakers: old.speakers.map((s) => (s.id === sp.id ? sp : s)) } : old,
      ),
  });
}
