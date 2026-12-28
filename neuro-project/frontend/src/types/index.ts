export type LivePayload = {
  timestamp?: number;
  enabled_bands?: string[];
  compare?: LivePayload & { participant?: string; session_id?: string };
  playback?: LivePayload & { participant?: string; session_id?: string };
  bands?: Record<string, { absolute: number; relative: number }>;
  bands_status?: "live" | "held" | "warming_up" | "fallback";
  bands_note?: string;
  baselineChange?: Record<string, number>;
  prediction?: string;
  confidence?: number;
  probabilities?: Record<string, number>;
  artifact?: { detected: boolean; type: string; blink_count?: number };
  signalQuality?: number;
  control?: {
    blink_edge?: boolean;
    blink_active?: boolean;
    eyes_closed?: boolean;
    prediction?: string;
  };
  psd?: { freqs: number[]; values: number[] };
  waveform?: {
    raw: number[];
    filtered: number[];
    envelope_min?: number[];
    envelope_max?: number[];
    time_s?: number[];
    sample_rate?: number;
    window_seconds?: number;
    coverage_seconds?: number;
    tick_us?: number;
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
  buzzer_cue_count?: number;
  led_active?: boolean;
  demo_mode: boolean;
  simulation_mode: boolean;
  playback_mode?: boolean;
  playback_session?: string;
  playback_participant?: string;
  ads_checking?: boolean;
  recording: boolean;
  signal_source?: string;
  firmware_mode?: string;
  test_mode?: boolean;
  repeat_period_samples?: number | null;
  recording_test_mode?: boolean;
  recording_block_reason?: string;
  recording_alert?: string;
  recording_period?: string;
  recording_label?: string;
  enabled_bands?: string[];
  compare_playback_active?: boolean;
  i2c_diag?: string;
  ads_recovery_hint?: string;
  experiment?: ExperimentState;
};

export type ExperimentTrial = {
  trial_id: string;
  condition: string;
  phase: "baseline" | "stimulus" | "recovery";
  trial_number: number;
  total_trials: number;
  remaining_seconds: number;
  phase_seconds?: number;
  instruction: string;
};

export type ExperimentTrialPlan = {
  trial_number: number;
  condition: string;
};

export type ExperimentState = {
  active: boolean;
  session_id?: string | null;
  protocol?: string | null;
  conditions?: string[];
  trials?: ExperimentTrialPlan[];
  trial_cap?: number;
  total_trials_planned?: number;
  current?: ExperimentTrial | null;
  trials_completed?: number;
};

export type ConditionSummary = {
  trials: number;
  mean_relative_bands: Record<string, number | null>;
  prediction_accuracy: number | null;
  mean_artifact_fraction: number | null;
};

export type ExperimentSummaryDoc = {
  session_id?: string | null;
  protocol?: string | null;
  status: "running" | "done" | "stopped" | "none";
  saved_at?: string;
  summary: {
    total_trials: number;
    overall_prediction_accuracy: number | null;
    conditions: Record<string, ConditionSummary>;
  };
  trials: Array<{ trial_id: string; trial_number: number; condition: string; prediction: string | null }>;
};

export type AppSettings = {
  enabled_bands: string[];
  participant_alias: string;
  serial_port: string | null;
  demo_mode: string;
  default_protocol: string;
};
