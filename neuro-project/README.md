# Neuro-project

Educational experimental biosignal analysis stack (ESP32 + AD8232 + ADS1015).

**Not a medical device.** Frequency bands are experimental spectral features, not diagnostic EEG.

## Structure

- `firmware/esp32/` — 500 Hz acquisition, CSV + Serial Plotter output
- `backend/app/` — acquisition, DSP, experiments, ML, FastAPI (REST + WebSocket)
- `frontend/` — Vite + React dashboard
- `tests/` — pytest suite (parser, DSP, experiments, API)
- `data/` — recordings (`raw/`), experiment results (`experiments/`), models, `settings.json`

## Quick start

Requirements: Python 3.12+ and Node 18+.

```powershell
cd neuro-project
python -m pip install -r requirements.txt
```

### Production (one process, one port)

```powershell
cd neuro-project
npm run start:prod
```

This installs frontend dependencies if missing, rebuilds `frontend/dist` when the
sources changed, and starts FastAPI, which serves the dashboard, the REST API and
the `/ws/live` stream on **http://127.0.0.1:8000**. Health check:
`http://127.0.0.1:8000/api/health`. Ctrl+C stops acquisition and flushes any open
recording before exiting.

Without Node at runtime (dashboard already built with `npm run build`):

```powershell
cd neuro-project
python -m backend.run_uvicorn
```

### Development (hot reload)

```powershell
cd neuro-project
npm start
```

Backend on :8000 plus the Vite dev server on **http://localhost:5173** (use this
URL in dev). Set `NEURO_PLOTTER=1` to also open the serial plotter window.

Other scripts (from `neuro-project/`):

| Command | What it does |
|---------|--------------|
| `npm run build` | `npm ci` + production build of the dashboard into `frontend/dist` |
| `npm test` | `pytest` + TypeScript type-check |
| `npm run upload` | Flash ESP32 firmware (PlatformIO) |
| `npm run plotter` | Standalone serial plotter |

Flags for `scripts/start.js`: `--prod`, `--rebuild` (force a dashboard build),
`--no-open` (don't launch a browser).

## Configuration

All settings are optional environment variables (see `.env.example`):

| Variable | Default | Purpose |
|----------|---------|---------|
| `NEURO_HOST` | `127.0.0.1` | Bind address. Use `0.0.0.0` only on a trusted network — the API has no authentication. |
| `NEURO_API_PORT` | `8000` | HTTP port |
| `NEURO_LOG_LEVEL` | `info` | `debug` / `info` / `warning` / `error` |
| `NEURO_LOG_JSON` | `0` | `1` = one JSON object per log line |
| `NEURO_CORS_ORIGINS` | Vite dev/preview origins | Comma-separated allowed origins (not needed when the backend serves the UI) |
| `NEURO_AUTO_CONNECT` | empty | `serial` or `demo` to start acquiring at boot |
| `NEURO_SERIAL_PORT` | `COM5` | Default serial port |
| `NEURO_DATA_DIR` | `neuro-project/data` | Where recordings, results, models and settings live |
| `NEURO_SERVE_FRONTEND` | `1` | Serve `frontend/dist` from the backend |
| `NEURO_FRONTEND_DIST` | `frontend/dist` | Alternative dashboard build location |
| `NEURO_PYTHON` | auto | Python used by `start.js` |

PowerShell example: `$env:NEURO_SERIAL_PORT="COM4"; npm run start:prod`.

User choices made in the dashboard — enabled bands, participant code, last serial
port, demo mode, last protocol — are persisted in `data/settings.json`
(`GET/PUT /api/settings`) and restored on restart.

## Features

- Live waveform, band powers, spectrum, artifact/blink detection and classifier output over WebSocket.
- Recording to `data/raw/<session>.csv` + `.json`, with per-sample labels, study period
  (`baseline`, `after_condition`, `after_nap`) and signal source. The JSON file also holds the
  firmware mode, the measured sample rate and any warnings. Files from before this change load
  with source `unknown`.
- **Recording rules**: a participant code such as `P01` is required (no names). Recording is
  refused, and a running recording is stopped, when the ADS1015 is missing or the test wave,
  the demo or a playback is on. Test mode allows these signals and shows a large red warning.
- **Repetition check**: warns when the signal repeats every fixed number of samples. Check a
  saved file with `GET /api/sessions/{id}/signal-check`.
- Automatic training skips recordings marked as test wave, demo or playback.
- Guided trials (`eyes_open_vs_closed`, `blink_response`, `all_states`) with buzzer cues
  (1 beep = start task, 2 = relax, 3 = finished) and automatic labelling/recording.
- **Trial results summary**: per-trial and per-condition mean relative band power,
  classifier agreement and artifact rate. Shown live on the Dashboard (Experiment
  section), saved to `data/experiments/<session>_summary.json` and into the session
  metadata. API: `GET /api/experiment/summary`, `GET /api/sessions/{id}/summary`.
- **Session management** (Dataset page): edit participant code / notes
  (`PATCH /api/sessions/{id}`), export one or many sessions as a ZIP
  (`POST /api/sessions/export` or `GET /api/sessions/export?ids=a,b`), delete,
  view trial results.
- Model training on labelled sessions, playback and live-vs-recorded comparison.

## API notes

- Interactive docs: `http://127.0.0.1:8000/docs`.
- All request bodies are validated (unknown fields, bad labels/protocols/ports,
  malformed session ids → HTTP 422).
- `GET /api/health` reports version, uptime, source/analysis-thread state, recording
  and model status.

## ESP32 upload

**Hold BOOT**, tap **EN/RESET**, keep holding BOOT until flash writes.

```powershell
cd neuro-project/firmware/esp32
python -m platformio run -t upload --upload-port COM5
```

Serial: **460800** (firmware and backend must match, so upload the new firmware before using this backend). Plotter series: `voltage`, `raw`, `lead_off`. Uploading from
the dashboard needs PlatformIO (`pip install -r requirements-dev.txt`).

## CLI acquisition

```powershell
python -m backend.app.cli_acquire --port COM5 --record --participant P01 --seconds 30
python -m backend.app.cli_acquire --demo --seconds 10
```

## Tests

```powershell
cd neuro-project
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd frontend; npx tsc --noEmit; npm run build
```

Tests run against a temporary data directory (`tests/conftest.py`), so they never
touch your recordings or trained model.

## Default signal settings

| Setting | Value |
|---------|-------|
| Sample rate | 500 Hz |
| High-pass | 0.5 Hz |
| Low-pass | 45 Hz |
| Delta | 0.5–4 Hz |
| Theta | 4–8 Hz |
| Alpha | 8–13 Hz |
| Beta | 13–30 Hz |
| Gamma | 30–45 Hz |
| Window | 4 s, 50% overlap (bands over 6 s) |
| Mains notch | 50 Hz |

## Wiring

See [docs/WIRING.md](docs/WIRING.md) — ESP32-only (no Mega/LCD).

## Known limitations

- AD8232/ADS1015 is not clinical EEG
- Gamma band is noise/muscle sensitive
- ML bootstrap uses synthetic data until real labeled sessions exist
- ESP32 auto-reset may require BOOT button for upload
- Single-user local tool: no authentication, one acquisition source at a time
