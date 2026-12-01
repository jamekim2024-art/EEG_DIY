import { apiGet, apiPost } from "../hooks/useLiveStream";

export type TrainStatus = {
  state: "idle" | "running" | "done" | "error";
  progress: number;
  message: string;
  trigger?: "manual" | "auto" | null;
  model_type?: string;
  balanced_accuracy_cv?: number;
  previous_balanced_accuracy_cv?: number | null;
  n_windows?: number;
  finished_at?: number;
};

export type TrainBody = {
  session_ids?: string[];
  labels?: Record<string, string>;
  allow_synthetic?: boolean;
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Start background training and poll until it finishes. Resolves with the final status. */
export async function trainInBackground(
  body: TrainBody,
  onProgress?: (s: TrainStatus) => void
): Promise<TrainStatus> {
  let status = (await apiPost("/models/train/start", body)) as TrainStatus;
  onProgress?.(status);
  const deadline = Date.now() + 10 * 60 * 1000;
  while (status.state === "running" && Date.now() < deadline) {
    await sleep(400);
    status = (await apiGet("/models/train/status")) as TrainStatus;
    onProgress?.(status);
  }
  if (status.state === "error") throw new Error(status.message || "Training failed");
  return status;
}

export function describeResult(s: TrainStatus): string {
  const acc = s.balanced_accuracy_cv;
  const prev = s.previous_balanced_accuracy_cv;
  const pct = (v: number) => `${Math.round(v * 1000) / 10}%`;
  if (acc === undefined) return "Model updated";
  let text = `Model updated — ${pct(acc)} on held-out trials`;
  if (prev !== undefined && prev !== null) {
    const d = (acc - prev) * 100;
    text += ` (${d >= 0 ? "+" : ""}${d.toFixed(1)} pts vs last)`;
  }
  if (s.n_windows) text += ` · ${s.n_windows} windows`;
  return text;
}
