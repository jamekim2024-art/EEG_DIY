"""Real-time inference."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

import joblib
import numpy as np

from backend.app.config import MODELS_DIR, config
from backend.app.ml.schemas import CLASS_LABELS, FEATURE_COLUMNS, FEATURE_SCHEMA_VERSION
from backend.app.signal_processing.artifacts import ArtifactResult, artifact_to_dict
from backend.app.signal_processing.band_power import calculate_band_powers
from backend.app.signal_processing.features import extract_features, window_sample_count
from backend.app.signal_processing.filters import preprocess_signal
from backend.app.signal_processing.normalization import baseline_changes
from backend.app.signal_processing.psd import calculate_psd
from backend.app.signal_processing.signal_quality import compute_signal_quality


# Live predictions are averaged over the last few analysis updates (~2 s) so
# the label does not flicker between neighbouring windows.
PROB_EMA_ALPHA = 0.5
MIN_CONFIDENCE = 0.45


class InferenceEngine:
    def __init__(self) -> None:
        self.model = None
        self.metadata: Dict = {}
        self.baseline_bands: Dict[str, float] = {}
        self._model_mtime: float = 0.0
        self._prob_ema: Dict[str, float] = {}
        self._load_model()

    def _load_model(self) -> None:
        path = MODELS_DIR / "model.joblib"
        meta = MODELS_DIR / "model_metadata.json"
        try:
            if path.exists():
                self.model = joblib.load(path)
                self._model_mtime = path.stat().st_mtime
            else:
                self.model = None
            self.metadata = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
        except Exception:  # corrupt/incompatible file: run without a model
            self.model = None
            self.metadata = {}
        self._prob_ema = {}

    def _maybe_reload(self) -> None:
        """Pick up a model retrained in another thread/process without a restart."""
        path = MODELS_DIR / "model.joblib"
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return
        if mtime != self._model_mtime:
            self._load_model()

    def reset_smoothing(self) -> None:
        self._prob_ema = {}

    def set_baseline_bands(self, bands: Dict) -> None:
        self.baseline_bands = {
            k: bands[k]["absolute"]
            for k in ("delta", "theta", "alpha", "beta", "gamma")
            if k in bands
        }

    def predict_window(
        self,
        x: np.ndarray,
        timestamp: int,
        artifact: ArtifactResult,
        lead_off: bool,
        effective_hz: float,
    ) -> Dict:
        fs = effective_hz if effective_hz > 1.0 else config.sampling_rate
        # Zero-phase once the window is long enough — causal filtering leaves a
        # startup transient that leaks into delta/theta on every update.
        filtered = preprocess_signal(x, realtime=x.size < max(64, int(fs)), fs=fs)
        min_samples = max(256, int(config.sampling_rate * 1.5))
        # Keep band powers live during brief lead-off / movement so the UI does not freeze;
        # clipping still blocks (ADC rails make relative bands meaningless).
        blocking = artifact.artifact_type in ("clipping",)
        bands_reliable = not blocking and x.size >= min_samples
        if bands_reliable:
            freqs, psd = calculate_psd(filtered, fs=fs)
            bands = calculate_band_powers(freqs, psd)
        else:
            freqs, psd = np.array([]), np.array([])
            bands = calculate_band_powers(freqs, psd)
        # Same window length and processing as training (see features.py).
        win = window_sample_count(fs)
        feats = extract_features(x[-win:] if x.size > win else x, fs=fs)
        self._maybe_reload()
        quality = compute_signal_quality(effective_hz, artifact, lead_off, len(x))

        # Honest defaults: no model -> NO_MODEL; artifact/old model -> UNCERTAIN.
        prediction = "NO_MODEL" if self.model is None else "UNCERTAIN"
        confidence = 0.0
        probabilities = {c: 0.0 for c in CLASS_LABELS}

        meta_version = int(self.metadata.get("feature_schema_version", 1))
        model_ok = meta_version == FEATURE_SCHEMA_VERSION
        # A blink is one of the classes we want to recognise, so it must not block
        # inference; clipping / movement / lead-off still do.
        usable = not artifact.detected or artifact.artifact_type == "blink_candidate"
        if self.model and feats and usable and model_ok:
            vec = np.nan_to_num(
                np.array([[feats.get(k, 0.0) for k in FEATURE_COLUMNS]], dtype=float),
                nan=0.0, posinf=0.0, neginf=0.0,
            )
            if hasattr(self.model, "predict_proba"):
                raw = dict(zip((str(c) for c in self.model.classes_), self.model.predict_proba(vec)[0]))
                for cls, p in raw.items():
                    old = self._prob_ema.get(cls)
                    self._prob_ema[cls] = float(p) if old is None else PROB_EMA_ALPHA * float(p) + (1 - PROB_EMA_ALPHA) * old
                total = sum(self._prob_ema.values()) or 1.0
                for cls, p in self._prob_ema.items():
                    probabilities[cls] = p / total
                prediction = max(self._prob_ema, key=self._prob_ema.get)
                confidence = probabilities[prediction]
                # Blinks are brief: trust the current window, not the average.
                if raw.get("BLINK", 0.0) >= 0.5:
                    prediction, confidence = "BLINK", float(raw["BLINK"])
                if confidence < MIN_CONFIDENCE:
                    prediction = "UNCERTAIN"
            else:
                prediction = str(self.model.predict(vec)[0])
                confidence = 1.0

        if self.model is not None and not model_ok:
            prediction = "RETRAIN_NEEDED"
        if artifact.artifact_type == "blink_candidate" and confidence == 0.0:
            # No trained model: fall back to the trace detector so blinks still show.
            prediction = "BLINK"
            probabilities["BLINK"] = 1.0
            confidence = 0.6

        post_abs = {k: bands[k]["absolute"] for k in ("delta", "theta", "alpha", "beta", "gamma")}
        changes = baseline_changes(self.baseline_bands, post_abs) if self.baseline_bands else {}
        psd_freqs, psd_vals = _thin_spectrum(freqs, psd)

        return {
            "timestamp": timestamp,
            "bands": bands,
            "bands_reliable": bands_reliable,
            "baselineChange": changes,
            "prediction": prediction,
            "confidence": confidence,
            "probabilities": probabilities,
            "artifact": artifact_to_dict(artifact),
            "signalQuality": quality,
            "psd": {"freqs": psd_freqs, "values": psd_vals},
        }


def _thin_spectrum(freqs: np.ndarray, psd: np.ndarray, max_bins: int = 96) -> tuple[list, list]:
    if freqs.size == 0:
        return [], []
    if freqs.size > max_bins:
        idx = np.linspace(0, freqs.size - 1, max_bins).astype(int)
        freqs = freqs[idx]
        psd = psd[idx]
    return np.round(freqs, 2).tolist(), np.round(psd, 8).tolist()
