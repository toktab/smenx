export type Status = "uploaded" | "transcribing" | "ready" | "failed";

export interface TranscriptSummary {
  id: number;
  version: number;
  model_id: string;
  language_code: string;
  word_count: number;
  audio_duration_ms: number | null;
  cost_usd_estimate: number | null;
  created_at: string | null;
}

export interface Recording {
  id: string;
  title: string;
  source: "upload" | "recording";
  original_filename: string | null;
  mime_type: string;
  file_size_bytes: number;
  duration_ms: number | null;
  status: Status;
  error_message: string | null;
  created_at: string | null;
  updated_at: string | null;
  preview: string | null;
  transcript: TranscriptSummary | null;
  versions: TranscriptSummary[];
  duplicate_of: string | null;
}

export type WordId = number | string; // string = client temp id until the server assigns one

export interface Word {
  id: WordId;
  position: number;
  type: "word" | "spacing" | "audio_event";
  text: string;
  original_text: string | null;
  start_ms: number | null;
  end_ms: number | null;
  speaker_id: number | null;
  logprob: number | null;
  is_edited: boolean;
  is_inserted: boolean;
  is_deleted: boolean;
}

export interface Speaker {
  id: number;
  provider_label: string;
  display_name: string;
  color: string | null;
}

export interface TranscriptData {
  transcript: TranscriptSummary;
  speakers: Speaker[];
  words: Word[];
}

export type WordOp =
  | { op: "replace"; word_id: WordId; text: string }
  | { op: "split"; word_id: WordId; texts: string[]; client_ids?: string[] }
  | { op: "merge"; word_ids: WordId[]; text: string }
  | { op: "insert"; after_word_id: WordId | null; text: string; start_ms?: number; end_ms?: number; client_id?: string }
  | { op: "delete"; word_id: WordId }
  | { op: "restore"; word_id: WordId }
  | { op: "retime"; word_id: WordId; start_ms: number; end_ms: number; text?: string };

export interface Health {
  db: string;
  elevenlabs_key: string;
  ffprobe: string;
  model: string;
  max_upload_mb: number;
  max_recording_minutes: number;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

async function parseError(r: Response): Promise<ApiError> {
  try {
    const body = await r.json();
    if (body?.error) return new ApiError(r.status, body.error.code, body.error.message);
  } catch {
    /* not json */
  }
  return new ApiError(r.status, "http_" + r.status, r.statusText || "Request failed");
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const headers: Record<string, string> = { ...(init?.headers as Record<string, string>) };
  let body = init?.body;
  if (init?.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  let r: Response;
  try {
    r = await fetch("/api" + path, { ...init, headers, body });
  } catch (e) {
    if ((e as Error)?.name === "AbortError") throw new ApiError(0, "aborted", "Cancelled");
    throw new ApiError(0, "network", "network");
  }
  if (!r.ok) throw await parseError(r);
  if (r.status === 204) return undefined as T;
  return (await r.json()) as T;
}

/** Upload with progress (fetch has no upload progress, so XHR). */
export function uploadRecording(
  file: Blob,
  opts: { filename: string; title?: string; source: "upload" | "recording"; force?: boolean; model_id?: string | null },
  onProgress?: (fraction: number) => void,
): { promise: Promise<Recording>; abort: () => void } {
  const xhr = new XMLHttpRequest();
  const promise = new Promise<Recording>((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file, opts.filename);
    fd.append("source", opts.source);
    if (opts.title) fd.append("title", opts.title);
    if (opts.force) fd.append("force", "true");
    if (opts.model_id) fd.append("model_id", opts.model_id);
    xhr.open("POST", "/api/recordings");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total);
    xhr.onload = () => {
      let body: any = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Recording);
      else reject(new ApiError(xhr.status, body?.error?.code ?? "upload_failed", body?.error?.message ?? "Upload failed"));
    };
    xhr.onerror = () => reject(new ApiError(0, "network", "network"));
    xhr.onabort = () => reject(new ApiError(0, "aborted", "aborted"));
    xhr.send(fd);
  });
  return { promise, abort: () => xhr.abort() };
}

export const audioUrl = (id: string) => `/api/recordings/${id}/audio`;
export const downloadUrl = (id: string) => `/api/recordings/${id}/audio?download=true`;
export const exportUrl = (tid: number, fmt: string) => `/api/transcripts/${tid}/export?format=${fmt}`;

export interface ModelInfo {
  id: string;
  name: string;
  description?: string;
  provider?: string;
}
export interface ProviderStatus {
  id: string;
  name: string;
  ok: boolean;
  status: string;
  message: string;
  count: number;
}
export interface CheckResult {
  ok: boolean;
  status: string;
  message: string;
  latency_ms?: number;
}
export interface AiModels extends CheckResult {
  models: ModelInfo[];
  default: string | null;
  providers?: ProviderStatus[];
}
export interface Flag {
  id: number;
  word_id: number;
  level: "yellow" | "red";
  reason: string | null;
  suggestion: string | null;
  status: "open" | "correct" | "replaced" | "dismissed";
  model_id: string;
}
export interface TranslationPara {
  speaker: string | null;
  start_ms: number;
  source: string;
  text: string;
}
export interface TranslationData {
  lang: string;
  model_id: string;
  paragraphs: TranslationPara[];
  outdated: boolean;
  updated_at: string;
}
