import type { LivePayload, SystemStatus } from "../types";

function wfKey(w: LivePayload["waveform"]) {
  if (!w) return "0";
  const s = w.filtered?.length ?? w.raw?.length ?? 0;
  const t = w.time_s?.length ? w.time_s[w.time_s.length - 1] : 0;
  return `${s}:${t}`;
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
    a.demo_mode === b.demo_mode
  );
}

export function dataStreamEqual(a: LivePayload, b: LivePayload): boolean {
  return (
    wfKey(a.waveform) === wfKey(b.waveform) &&
    a.prediction === b.prediction &&
    a.timestamp === b.timestamp &&
    JSON.stringify(a.bands) === JSON.stringify(b.bands)
  );
}