import { useEffect, useState } from "react";
import type { SectionKey, DashboardPrefs } from "../hooks/useDashboardPrefs";
import { PROJECT_RECORDINGS_PATH } from "../lib/sessions";
import { apiGet, apiPost } from "../hooks/useLiveStream";
import { ConnectionBar } from "./ConnectionBar";
import { describeResult, trainInBackground } from "../lib/training";
import type { AppSettings, SystemStatus } from "../types";

const SECTION_LABELS: { key: SectionKey; label: string }[] = [
  { key: "status", label: "System status" },
  { key: "waveform", label: "Live waveform" },
  { key: "plotter", label: "Serial plotter view" },
  { key: "bands", label: "Frequency bands" },
  { key: "spectrum", label: "Spectrum chart" },
  { key: "ai", label: "AI classifier" },
  { key: "artifacts", label: "Artifacts" },
  { key: "experiment", label: "Experiment" },
];

const TRIAL_CAP = 20;

const EXPERIMENTS: {
  protocol: string;
  label: string;
  hint: string;
  trialCount: number;
  conditions: string[];
}[] = [
  {
    protocol: "eyes_open_vs_closed",
    label: "Eyes open / closed",
    hint: "20 trials max · ~4 min",
    trialCount: 20,
    conditions: ["EYES_OPEN", "EYES_CLOSED"],
  },
  {
    protocol: "blink_response",
    label: "Blink",
    hint: "10 trials · ~1 min",
    trialCount: 10,
    conditions: ["BLINK"],
  },
  {
    protocol: "all_states",
    label: "All states",
    hint: "20 trials max · ~4 min",
    trialCount: 20,
    conditions: ["EYES_OPEN", "EYES_CLOSED", "BLINK", "REST"],
  },
];

type Props = {
  prefs: DashboardPrefs;
  status: SystemStatus | null;
  wsConnected: boolean;
  backendOnline: boolean | null;
  onPrefsChange: (patch: Partial<DashboardPrefs>) => void;
  onToggleSection: (key: SectionKey) => void;
  onResetSections: () => void;
  onMessage: (text: string, type?: "ok" | "err" | "info") => void;
};

export function DashboardSidebar({
  prefs,
  status,
  wsConnected,
  backendOnline,
  onPrefsChange,
  onToggleSection,
  onResetSections,
  onMessage,
}: Props) {
  async function safeAction(label: string, path: string, body?: unknown) {
    if (backendOnline === false) {
      onMessage("Backend offline — run npm start in neuro-project folder", "err");
      return;
    }
    try {
      await apiPost(path, body);
      onMessage(label, "ok");
    } catch (e) {
      onMessage(e instanceof Error ? e.message : "Failed", "err");
    }
  }

  const actionsDisabled = backendOnline === false;
  const [trainState, setTrainState] = useState<string | null>(null);

  async function trainAll() {
    try {
      const res = await trainInBackground({}, (s) =>
        setTrainState(`Training… ${Math.round((s.progress ?? 0) * 100)}%`)
      );
      onMessage(describeResult(res), "ok");
    } catch (e) {
      onMessage(e instanceof Error ? e.message : "Training failed", "err");
    } finally {
      setTrainState(null);
    }
  }
  const experimentActive = Boolean(status?.experiment?.active);
  const [subjectName, setSubjectName] = useState("subject_a");
  useEffect(() => {
    let cancelled = false;
    apiGet("/settings")
      .then((s) => {
        const alias = (s as AppSettings).participant_alias;
        if (!cancelled && alias && alias !== "anonymous") setSubjectName(alias);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const setLabel = (label: string) =>
    safeAction(`Label: ${label || "cleared"}`, "/recording/label", { label });

  async function stopRecording() {
    if (backendOnline === false) {
      onMessage("Backend offline — run npm start in neuro-project folder", "err");
      return;
    }
    try {
      const meta = (await apiPost("/recording/stop", {})) as {
        session_id?: string;
        sample_count?: number;
        active?: boolean;
        message?: string;
        saved_csv?: string;
        saved_json?: string;
      };
      if (meta?.active === false && !meta.session_id) {
        onMessage(meta.message ?? "No recording was in progress — click Start recording first", "info");
        return;
      }
      const sid = meta?.session_id;
      const n = meta?.sample_count ?? 0;
      if (sid) {
        const csv = meta.saved_csv ?? `data/raw/${sid}.csv`;
        const json = meta.saved_json ?? `data/raw/${sid}.json`;
        if (n > 0) {
          onMessage(
            `Saved ${n} samples → ${PROJECT_RECORDINGS_PATH}${sid} (${csv}, ${json})`,
            "ok"
          );
        } else {
          onMessage(
            `Recording stopped (${sid}) — empty file in ${PROJECT_RECORDINGS_PATH}; connect signal and record longer`,
            "info"
          );
        }
      } else {
        onMessage(meta?.message ?? "Recording stopped", "ok");
      }
    } catch (e) {
      onMessage(e instanceof Error ? e.message : "Stop failed", "err");
    }
  }

  return (
    <aside className={`dash-sidebar ${prefs.sidebarOpen ? "open" : "closed"}`} aria-label="Connection, recording and display settings">
      <ConnectionBar
        serialPort={prefs.serialPort}
        demoMode={prefs.demoMode}
        status={status}
        wsConnected={wsConnected}
        onPortChange={(serialPort) => onPrefsChange({ serialPort })}
        onDemoModeChange={(demoMode) => onPrefsChange({ demoMode })}
        onMessage={onMessage}
      />

      <div className="card">
        <h3 className="card-title">Display</h3>
        <label className="field">
          <span>Waveform source</span>
          <select
            value={prefs.waveMode}
            onChange={(e) => onPrefsChange({ waveMode: e.target.value as "raw" | "filtered" })}
          >
            <option value="filtered">Filtered (recommended)</option>
            <option value="raw">Raw ADC</option>
          </select>
        </label>
        <label className="field">
          <span>Chart height — {prefs.chartHeight}px</span>
          <input
            type="range"
            min={180}
            max={480}
            step={20}
            value={prefs.chartHeight}
            onChange={(e) => onPrefsChange({ chartHeight: Number(e.target.value) })}
          />
        </label>
        <label className="check-row">
          <input
            type="checkbox"
            checked={prefs.hardwareMode}
            onChange={(e) => onPrefsChange({ hardwareMode: e.target.checked })}
          />
          Live subject mode (real electrodes, no auto-demo)
        </label>
        <label className="check-row">
          <input
            type="checkbox"
            checked={prefs.autoConnect}
            onChange={(e) => onPrefsChange({ autoConnect: e.target.checked })}
          />
          Auto-connect on load
        </label>
      </div>

      <div className="card">
        <div className="card-head-row">
          <h3 className="card-title">Visible panels</h3>
          <button type="button" className="btn-link" onClick={onResetSections}>
            Reset
          </button>
        </div>
        <div className="check-grid">
          {SECTION_LABELS.map(({ key, label }) => (
            <label key={key} className="check-row">
              <input type="checkbox" checked={prefs.sections[key]} onChange={() => onToggleSection(key)} />
              {label}
            </label>
          ))}
        </div>
      </div>

      <div className="card">
        <h3 className="card-title">Recording &amp; labels</h3>
        <label className="field">
          <span>Subject name</span>
          <input
            type="text"
            value={subjectName}
            onChange={(e) => setSubjectName(e.target.value)}
            placeholder="participant alias"
          />
        </label>
        <div className="label-chip-row">
          {["BLINK", "EYES_OPEN", "EYES_CLOSED", "REST", ""].map((l) => (
            <button
              key={l || "clear"}
              type="button"
              className={`btn chip ${status?.recording_label === l ? "active" : "ghost"}`}
              disabled={actionsDisabled || experimentActive}
              onClick={() => setLabel(l)}
            >
              {l || "Clear label"}
            </button>
          ))}
        </div>
        <div className="btn-stack">
          <button
            className="btn secondary"
            disabled={actionsDisabled}
            onClick={() =>
              safeAction("Recording started", "/recording/start", {
                participant_alias: subjectName,
                protocol: "manual",
              })
            }
          >
            Start recording
          </button>
          <button className="btn ghost" disabled={actionsDisabled} onClick={() => stopRecording()}>
            Stop recording (save to project)
          </button>
        </div>
        <h4 className="card-subtitle">Guided trials</h4>
        <p className="hint">
          Each run stops after <strong>{TRIAL_CAP} trials</strong>. Labels and buzzer cues are automatic.
        </p>
        <ul className="experiment-protocol-list">
          {EXPERIMENTS.map((e) => (
            <li key={e.protocol} className="experiment-protocol-item">
              <div className="experiment-protocol-head">
                <strong>{e.label}</strong>
                <span className="muted">{e.hint}</span>
              </div>
              <p className="muted trial-counter-caption">Trials (1 … {e.trialCount})</p>
              <ul className="experiment-trial-counter-list" aria-label={`${e.trialCount} numbered trials`}>
                {Array.from({ length: e.trialCount }, (_, i) => (
                  <li key={i + 1}>
                    <span className="trial-num">{i + 1}</span>
                  </li>
                ))}
              </ul>
              <ul className="experiment-condition-list compact" aria-label="Condition types in this protocol">
                {e.conditions.map((c) => (
                  <li key={c}>{c.replace(/_/g, " ")}</li>
                ))}
              </ul>
              <button
                type="button"
                className="btn secondary btn-block"
                disabled={actionsDisabled || experimentActive}
                onClick={() =>
                  safeAction(`${e.label} trials started`, "/experiment/start", {
                    protocol: e.protocol,
                    participant_alias: subjectName,
                  })
                }
              >
                Start {e.label}
              </button>
            </li>
          ))}
        </ul>
        <div className="btn-stack">
          <button
            className="btn ghost"
            disabled={actionsDisabled || !experimentActive}
            onClick={() => safeAction("Experiment stopped", "/experiment/stop")}
          >
            Stop experiment
          </button>
          <button
            className="btn ghost"
            disabled={actionsDisabled}
            onClick={() =>
              safeAction(
                status?.esp32_connected ? "Buzzer test beep sent" : "Buzzer cue (simulated — connect ESP32 to hear it)",
                "/buzzer/test"
              )
            }
          >
            Test buzzer
          </button>
          <button className="btn secondary" disabled={actionsDisabled || trainState !== null} onClick={() => trainAll()}>
            {trainState ?? "Train model"}
          </button>
        </div>
      </div>
    </aside>
  );
}
