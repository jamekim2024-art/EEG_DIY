import { apiUrl } from "../hooks/apiClient";
import { apiGet } from "../hooks/useLiveStream";

export type SessionMeta = {
  session_id: string;
  participant_alias?: string;
  sample_count?: number;
  experiment_protocol?: string;
  started_at?: string;
  ended_at?: string;
  notes?: string;
  sampling_rate?: number;
  labeled_rows?: number;
  label_counts?: Record<string, number>;
  duration_seconds?: number;
};

export function formatSessionWhen(iso?: string) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

export function formatDuration(seconds?: number, sampleCount?: number, rate = 500) {
  const s = seconds ?? (sampleCount && rate ? sampleCount / rate : undefined);
  if (s === undefined || Number.isNaN(s)) return "—";
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = Math.floor(s / 60);
  const r = Math.round(s % 60);
  return `${m} min ${r} s`;
}

export function formatLabelSummary(counts?: Record<string, number>) {
  if (!counts) return "No per-row labels";
  const parts = Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([k, n]) => `${k.replace(/_/g, " ")} (${n})`);
  return parts.length ? parts.join(", ") : "No per-row labels";
}

function triggerBrowserDownload(url: string, filename: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** Optional: browser export to the user's Downloads folder (project copy stays in data/raw/). */
export async function exportSessionToDownloads(
  sessionId: string,
  hint?: Pick<SessionMeta, "participant_alias" | "started_at">
) {
  let detail = hint;
  if (!hint?.started_at) {
    try {
      detail = { ...hint, ...((await apiGet(`/sessions/${encodeURIComponent(sessionId)}`)) as SessionMeta) };
    } catch {
      detail = hint ?? { participant_alias: undefined, started_at: undefined };
    }
  }
  const alias = (detail?.participant_alias || "recording").replace(/[^\w.-]+/g, "_");
  const stamp = detail?.started_at ? detail.started_at.slice(0, 10) : "session";
  const base = `${alias}_${stamp}_${sessionId.slice(0, 8)}`;
  triggerBrowserDownload(apiUrl(`/sessions/${encodeURIComponent(sessionId)}/download/csv`), `${base}.csv`);
  triggerBrowserDownload(apiUrl(`/sessions/${encodeURIComponent(sessionId)}/download/json`), `${base}.json`);
}

/** @deprecated Use exportSessionToDownloads — recordings default to project data/raw/ only. */
export const downloadSessionToDevice = exportSessionToDownloads;

export const PROJECT_RECORDINGS_PATH = "neuro-project/data/raw/";