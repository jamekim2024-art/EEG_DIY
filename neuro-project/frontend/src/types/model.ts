export type ModelMetrics = {
  balanced_accuracy_cv?: number;
  accuracy_cv?: number;
  f1_macro_cv?: number;
  confusion_labels?: string[];
  accuracy_train?: number;
  f1_macro_train?: number;
  confusion_matrix?: number[][];
  classification_report?: string;
};

export type ModelMetadata = {
  model_type: string;
  training_date: string;
  data_source?: string;
  session_ids?: string[];
  feature_list: string[];
  classes: string[];
  sampling_frequency: number;
  filter_config: {
    highpass_hz: number;
    lowpass_hz: number;
    mains_frequency: number;
  };
  window_duration: number;
  window_step?: number;
  class_counts?: Record<string, number>;
  n_windows?: number;
  n_groups?: number;
  cv_strategy?: "trial_holdout" | "window_holdout";
  cv_folds?: number;
  training_seconds?: number;
  previous_balanced_accuracy_cv?: number | null;
  validation_metrics: ModelMetrics;
  all_models?: Record<string, ModelMetrics>;
};

export type ModelsResponse = {
  trained: boolean;
  metadata?: ModelMetadata;
};

export type HistoryEntry = {
  training_date: string;
  model_type: string;
  data_source: string;
  balanced_accuracy_cv: number;
  n_windows: number;
  n_groups: number;
  classes: string[];
  cv_strategy: string;
  training_seconds: number;
};
