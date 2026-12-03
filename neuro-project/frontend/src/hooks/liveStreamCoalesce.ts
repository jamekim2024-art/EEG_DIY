import type { LivePayload, SystemStatus } from "../types";

function wfKey(w: LivePayload["waveform"]) {
  if (!w) return "0";
  const s = w.filtered?.length ?? w.raw?.length ?? 0;
  const t = w.time_s?.length ? w.time_s[w.time_s.length - 1] : 0;
  const t0 = w.time_s?.[0] ?? 0;
  const tick = w.tick_us ?? 0;
  const f = w.filtered;
  if (!f?.length) return `${s}:${t}`;
  const first = f[0];
  const last = f[f.length - 1];
  const mid = f[Math.floor(f.length / 2)];
  let min = f[0];
  let max = f[0];
  const step = Math.max(1, Math.floor(f.length / 32));
  for (let i = 0; i < f.length; i += step) {
    const v = f[i];
    if (v < min) min = v;
    if (v > max) max = v;
  }
  return `${tick}:${s}:${t0.toFixed(4)}:${t}:${first.toFixed(4)}:${last.toFixed(4)}:${mid.toFixed(4)}`;
}

function bandsKey(bands: LivePayload["bands"]) {
  if (!bands) return "";
  const keys = ["delta", "theta", "alpha", "beta", "gamma"] as const;
  return keys
    .map((k) => {
      const rel = bands[k]?.relative;
      return rel === undefined ? "x" : rel.toFixed(4);
    })
    .join(",");
}

function experimentKey(s: SystemStatus) {
  const e = s.experiment;
  if (!e) return "";
  const c = e.current;
  const remaining = c ? Math.ceil(c.remaining_seconds) : -1;
  return `${e.active}:${e.protocol}:${e.trials_completed}:${c?.trial_number}:${c?.phase}:${remaining}`;
}

export function statusStreamEqual(a: SystemStatus | null | undefined, b: SystemStatus | null | undefined): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  return (
    a.lead_status === b.lead_status &&
    a.esp32_connected === b.esp32_connected &&
    a.buzzer_active === b.buzzer_active &&
    a.buzzer_reason === b.buzzer_reason &&
    a.recording === b.recording &&
    a.recording_label === b.recording_label &&
    a.playback_mode === b.playback_mode &&
    a.demo_mode === b.demo_mode &&
    a.buzzer_cue_count === b.buzzer_cue_count &&
    experimentKey(a) === experimentKey(b)
  );
}

export function dataStreamEqual(a: LivePayload, b: LivePayload): boolean {
  return (
    wfKey(a.waveform) === wfKey(b.waveform) &&
    a.prediction === b.prediction &&
    a.timestamp === b.timestamp &&
    bandsKey(a.bands) === bandsKey(b.bands) &&
    a.bands_status === b.bands_status &&
    a.bands_note === b.bands_note &&
    Math.round((a.confidence ?? 0) * 100) === Math.round((b.confidence ?? 0) * 100) &&
    a.artifact?.type === b.artifact?.type &&
    a.artifact?.blink_count === b.artifact?.blink_count
  );
}