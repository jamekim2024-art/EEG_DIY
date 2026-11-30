import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiPost } from "../hooks/useLiveStream";
import type { LivePayload } from "../types";

const BANDS = [
  { key: "delta", label: "Delta", range: "0.5–4 Hz", color: "#c084fc" },
  { key: "theta", label: "Theta", range: "4–8 Hz", color: "#818cf8" },
  { key: "alpha", label: "Alpha", range: "8–13 Hz", color: "#38bdf8" },
  { key: "beta", label: "Beta", range: "13–30 Hz", color: "#34d399" },
  { key: "gamma", label: "Gamma", range: "30–45 Hz", color: "#fbbf24", warn: true },
];

export function BandCards({
  data,
  showToggles = true,
}: {
  data: LivePayload;
  showToggles?: boolean;
}) {
  const [enabled, setEnabled] = useState<string[]>(data.enabled_bands ?? BANDS.map((b) => b.key));
  const bandTogglePending = useRef(false);

  useEffect(() => {
    if (bandTogglePending.current) return;
    if (data.enabled_bands?.length) {
      setEnabled(data.enabled_bands);
    }
  }, [data.enabled_bands]);

  const toggleBand = useCallback(
    async (key: string) => {
      const next = enabled.includes(key)
        ? enabled.filter((k) => k !== key)
        : [...enabled, key];
      if (next.length === 0) return;
      bandTogglePending.current = true;
      setEnabled(next);
      try {
        await apiPost("/bands", { enabled: next });
      } catch {
        setEnabled(data.enabled_bands ?? BANDS.map((b) => b.key));
      } finally {
        window.setTimeout(() => {
          bandTogglePending.current = false;
        }, 400);
      }
    },
    [data.enabled_bands, enabled]
  );

  const hasData = Boolean(data.bands && Object.keys(data.bands).length);
  if (!hasData) {
    return <p className="muted center">Waiting for band power data…</p>;
  }

  return (
    <div className="band-section">
      {showToggles && (
        <p className="hint band-hint">
          Toggle bands to measure and display only the ranges you need. Relative power sums over enabled bands.
        </p>
      )}
      <div className="band-grid">
        {BANDS.map((b) => {
          const active = enabled.includes(b.key);
          const band = data.bands?.[b.key];
          const rel = active && band ? Math.round(band.relative * 100) : 0;
          const change = data.baselineChange?.[b.key];
          return (
            <div
              className={`band-card ${active ? "" : "band-disabled"}`}
              key={b.key}
              style={{ borderTopColor: b.color }}
            >
              <div className="band-top">
                {showToggles ? (
                  <label className="band-toggle">
                    <input type="checkbox" checked={active} onChange={() => toggleBand(b.key)} />
                    <span className="band-title">{b.label}</span>
                  </label>
                ) : (
                  <span className="band-title">{b.label}</span>
                )}
                <span className="band-range">{b.range}</span>
              </div>
              <div className="band-value">{rel}%</div>
              <div className="band-bar">
                <div
                  className="band-bar-fill"
                  style={{ width: `${Math.min(100, rel)}%`, background: b.color, opacity: active ? 1 : 0.25 }}
                />
              </div>
              <div className="band-sub">
                Absolute: {band?.absolute?.toFixed(3) ?? "—"}
                {change !== undefined && active && (
                  <span className={change >= 0 ? "up" : "down"}>
                    {" "}
                    · {change >= 0 ? "+" : ""}
                    {change.toFixed(0)}% vs baseline
                  </span>
                )}
              </div>
              {b.key === "delta" && active && (
                <div className="warn subtle">Short windows resolve delta coarsely below ~1 Hz.</div>
              )}
              {b.warn && active && <div className="warn">High frequency — may include muscle noise</div>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function StatusPanel({
  status,
  simulation,
  signalQuality,
}: {
  status: Record<string, unknown> | null;
  simulation: boolean;
  signalQuality?: number;
}) {
  if (!status) return <p className="muted">Loading status…</p>;

  const quality = signalQuality ?? 0;
  const qualityLabel = quality >= 70 ? "Good" : quality >= 40 ? "Fair" : "Poor";

  const lead = String(status.lead_status ?? "waiting");
  const adsChecking = Boolean(status.ads_checking);
  const rows = [
    { label: "ESP32", ok: Boolean(status.esp32_connected), text: status.esp32_connected ? "Connected" : "Not connected" },
    {
      label: "ADS1015",
      ok: Boolean(status.ads1015_detected) || Boolean(status.fallback_mode) || adsChecking,
      text: status.ads1015_detected
        ? "Detected"
        : status.fallback_mode
          ? "Fallback (test mode)"
          : adsChecking
            ? "Checking…"
            : "Not detected",
    },
    { label: "Sample rate", ok: true, text: `~${(status.sample_rate_hz as number) ?? 0} Hz` },
    { label: "Lead", ok: lead === "connected", text: lead },
    { label: "Quality", ok: quality >= 40, text: `${quality} (${qualityLabel})` },
  ];

  return (
    <div className="status-grid">
      {Boolean(status.fallback_mode) && (
        <div className="fallback-info">
          <strong>Fallback test mode</strong> — ADS1015 not wired yet. You still get live charts, lead-off, LED, and
          buzzer. Waveform is synthetic until I2C is fixed.
        </div>
      )}
      {rows.map((r) => (
        <div className={`status-item ${r.ok ? "ok-item" : "warn-item"}`} key={r.label}>
          <span className="status-label">{r.label}</span>
          <span className="status-value">{r.text}</span>
        </div>
      ))}
      {!status.ads1015_detected &&
        Boolean(status.esp32_connected) &&
        !simulation &&
        !status.fallback_mode &&
        !adsChecking && (
        <div className="ads-help">
          <strong>ADS1015 not detected</strong> — check:
          <ul>
            <li>VDD → ESP32 <strong>3.3 V</strong> pin — never 5 V</li>
            <li>GND → ESP32 GND (common with AD8232)</li>
            <li>SDA → GPIO<strong>21</strong>, SCL → GPIO<strong>22</strong></li>
            <li>ADDR → <strong>GND</strong> (address 0x48)</li>
            <li>Signal: AD8232 OUT → 1 kΩ → ADS1015 A0 (+ 10 nF to GND)</li>
          </ul>
        </div>
      )}
      <p className="safety">Educational research prototype. Not a medical device.</p>
    </div>
  );
}

export function AiPanel({ data }: { data: LivePayload }) {
  const probs = data.probabilities ?? {};
  const entries = Object.entries(probs);
  const pred = data.prediction?.replace(/_/g, " ") ?? "—";
  const conf = Math.round((data.confidence ?? 0) * 100);

  return (
    <div className="ai-panel">
      <div className="prediction">{pred}</div>
      <div className="conf-bar-wrap">
        <div className="conf-bar" style={{ width: `${conf}%` }} />
      </div>
      <p className="conf-label">Confidence: {conf}%</p>
      {entries.length > 0 && (
        <ul className="prob-list">
          {entries.map(([k, v]) => (
            <li key={k}>
              <span>{k.replace(/_/g, " ")}</span>
              <span>{Math.round(v * 100)}%</span>
            </li>
          ))}
        </ul>
      )}
      {!entries.length && <p className="muted">Train a model from the sidebar to see predictions.</p>}
    </div>
  );
}

export function ArtifactPanel({ data }: { data: LivePayload }) {
  const a = data.artifact;
  const items = [
    { label: "Status", value: a?.detected ? `Detected: ${a.type}` : "Clean", warn: Boolean(a?.detected) },
    { label: "Lead off", value: a?.type === "lead_off" ? "Yes" : "No", warn: a?.type === "lead_off" },
    { label: "Blink", value: a?.type === "blink_candidate" ? "Possible" : "No", warn: a?.type === "blink_candidate" },
    { label: "Clipping", value: a?.type === "clipping" ? "Yes" : "No", warn: a?.type === "clipping" },
  ];

  return (
    <ul className="artifact-list">
      {items.map((i) => (
        <li key={i.label} className={i.warn ? "warn-item" : ""}>
          <span>{i.label}</span>
          <span>{i.value}</span>
        </li>
      ))}
    </ul>
  );
}

export function BandCompareChart({
  live,
  saved,
  enabled,
}: {
  live: LivePayload;
  saved: LivePayload;
  enabled: string[];
}) {
  const keys = BANDS.map((b) => b.key).filter((k) => enabled.includes(k));
  if (!keys.length) return null;
  const max = 100;
  return (
    <div className="compare-bars">
      {keys.map((k) => {
        const l = Math.round((live.bands?.[k]?.relative ?? 0) * 100);
        const s = Math.round((saved.bands?.[k]?.relative ?? 0) * 100);
        const meta = BANDS.find((b) => b.key === k);
        return (
          <div className="compare-bar-row" key={k}>
            <span className="compare-bar-label">{meta?.label ?? k}</span>
            <div className="compare-bar-pair">
              <div className="compare-bar-track" title="Saved subject">
                <div className="compare-bar-fill saved" style={{ width: `${(s / max) * 100}%` }} />
              </div>
              <div className="compare-bar-track" title="Live subject">
                <div className="compare-bar-fill live" style={{ width: `${(l / max) * 100}%` }} />
              </div>
            </div>
            <span className="compare-bar-nums">
              {s}% / {l}%
            </span>
          </div>
        );
      })}
      <p className="hint">Left bar per row = saved · right bar = live</p>
    </div>
  );
}

export function useSessionList() {
  const [sessions, setSessions] = useState<
    { session_id: string; participant_alias?: string; sample_count?: number }[]
  >([]);
  useEffect(() => {
    apiGet("/sessions").then((s) => setSessions(s as typeof sessions));
  }, []);
  return sessions;
}