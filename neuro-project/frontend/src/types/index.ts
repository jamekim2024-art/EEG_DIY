export type LivePayload = {
  timestamp?: number;
  enabled_bands?: string[];
  compare?: LivePayload & { participant?: string; session_id?: string };
  playback?: LivePayload & { participant?: string; session_id?: string };
  bands?: Record<string, { absolute: number; relative: number }>;
  baselineChange?: Record<string, number>;
  prediction?: string;
  confidence?: number;
  probabilities?: Record<string, number>;
  artifact?: { detected: boolean; type: string };
  signalQuality?: number;
  psd?: { freqs: number[]; values: number[] };
  waveform?: {
    raw: number[];
    filtered: number[];
    time_s?: number[];
    sample_rate?: number;
    units?: string;
    y_center?: number;
  };
  status?: Record<string, unknown>;
};

export type SystemStatus = {
  esp32_connected: boolean;
  ads1015_detected: boolean;
  fallback_mode?: boolean;
  sample_rate_hz: number;
  lead_status: string;
  buzzer_active?: boolean;
  buzzer_reason?: "lead" | "label_cue" | null;
  led_active?: boolean;
  demo_mode: boolean;
  simulation_mode: boolean;
  playback_mode?: boolean;
  playback_session?: string;
  playback_participant?: string;
  ads_checking?: boolean;
  recording: boolean;
  recording_label?: string;
  enabled_bands?: string[];
  compare_playback_active?: boolean;
};
