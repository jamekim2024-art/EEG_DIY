"""Neuro-project application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("NEURO_DATA_DIR") or (PROJECT_ROOT / "data")).resolve()
RAW_DIR = DATA_DIR / "raw"
REFERENCE_DIR = DATA_DIR / "reference"
PROCESSED_DIR = DATA_DIR / "processed"
EXPERIMENTS_DIR = DATA_DIR / "experiments"
MODELS_DIR = DATA_DIR / "models"


@dataclass
class AppConfig:
    sampling_rate: float = 500.0
    # Must match SERIAL_BAUD in firmware/esp32/src/main.cpp.
    serial_baud: int = 460800
    serial_port: str = "COM5"
    buffer_seconds: float = 30.0

    highpass_hz: float = 0.5
    lowpass_hz: float = 45.0
    mains_frequency: float = 50.0
    use_notch: bool = True

    delta_band: Tuple[float, float] = (0.5, 4.0)
    theta_band: Tuple[float, float] = (4.0, 8.0)
    alpha_band: Tuple[float, float] = (8.0, 13.0)
    beta_band: Tuple[float, float] = (13.0, 30.0)
    gamma_band: Tuple[float, float] = (30.0, 45.0)
    spectrum_min_hz: float = 0.5
    spectrum_max_hz: float = 45.0

    window_seconds: float = 4.0
    # Classifier windows: short enough to fit inside a 2 s blink trial and to
    # yield many training examples per trial; same length used live.
    ml_window_seconds: float = 2.0
    ml_window_step_seconds: float = 0.5
    ml_trim_seconds: float = 0.5  # skip reaction time at the start of each labeled segment
    band_analysis_seconds: float = 6.0
    window_overlap: float = 0.5
    band_ui_ema_alpha: float = 0.28

    baseline_seconds: float = 2.0
    stimulus_seconds: float = 5.0
    recovery_seconds: float = 3.0

    hardware_version: str = "AD8232+ADS1015+ESP32"
    ui_update_hz: float = 15.0
    ui_waveform_max_points: int = 1200
    ui_waveform_seconds: float = 12.0
    analysis_update_hz: float = 4.5

    demo_mode: bool = False

    band_names: Tuple[str, ...] = field(
        default_factory=lambda: ("delta", "theta", "alpha", "beta", "gamma")
    )


def ensure_data_dirs() -> None:
    for d in (RAW_DIR, REFERENCE_DIR, PROCESSED_DIR, EXPERIMENTS_DIR, MODELS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_list(name: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return tuple(part.strip() for part in raw.split(",") if part.strip())


DEFAULT_CORS_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
)


@dataclass(frozen=True)
class ServerSettings:
    """Deployment settings, read once from ``NEURO_*`` environment variables.

    Signal-processing parameters stay in :class:`AppConfig`; this holds only what
    differs between a dev laptop and a production install.
    """

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "info"
    log_json: bool = False
    cors_origins: Tuple[str, ...] = DEFAULT_CORS_ORIGINS
    auto_connect: str = ""  # "", "serial" or "demo"
    serial_port: str = "COM5"
    frontend_dist: Optional[Path] = None
    serve_frontend: bool = True

    @classmethod
    def from_env(cls) -> "ServerSettings":
        dist_raw = os.environ.get("NEURO_FRONTEND_DIST")
        dist = Path(dist_raw).resolve() if dist_raw else PROJECT_ROOT / "frontend" / "dist"
        try:
            port = int(os.environ.get("NEURO_API_PORT", "8000"))
        except ValueError as exc:
            raise ValueError("NEURO_API_PORT must be an integer") from exc
        if not 1 <= port <= 65535:
            raise ValueError("NEURO_API_PORT must be between 1 and 65535")
        auto = os.environ.get("NEURO_AUTO_CONNECT", "").strip().lower()
        if auto not in ("", "serial", "demo"):
            raise ValueError("NEURO_AUTO_CONNECT must be empty, 'serial' or 'demo'")
        return cls(
            host=os.environ.get("NEURO_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=port,
            log_level=os.environ.get("NEURO_LOG_LEVEL", "info").strip().lower() or "info",
            log_json=_env_bool("NEURO_LOG_JSON"),
            cors_origins=_env_list("NEURO_CORS_ORIGINS", DEFAULT_CORS_ORIGINS),
            auto_connect=auto,
            serial_port=os.environ.get("NEURO_SERIAL_PORT", "COM5").strip() or "COM5",
            frontend_dist=dist,
            serve_frontend=_env_bool("NEURO_SERVE_FRONTEND", True),
        )


settings = ServerSettings.from_env()

config = AppConfig(serial_port=settings.serial_port)
