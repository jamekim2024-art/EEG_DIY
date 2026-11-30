import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import type { LivePayload } from "../types";
import { apiGet, apiPost, useLiveStream } from "../hooks/useLiveStream";
import { BandCards, BandCompareChart } from "../components/Panels";
import { LiveBiosignalChart, SpectrumChart } from "../components/Charts";

type SessionMeta = {
  session_id: string;
  participant_alias?: string;
  sample_count?: number;
};

export function ComparePage() {
  const { data, status, hasSignal, backendOnline } = useLiveStream();
  const [savedSnap, setSavedSnap] = useState<LivePayload | null>(null);
  const saved = (data.compare ?? savedSnap ?? data.playback) as LivePayload | undefined;
  const enabled = data.enabled_bands ?? status?.enabled_bands ?? ["delta", "theta", "alpha", "beta", "gamma"];
  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const [pick, setPick] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const location = useLocation();
  const [searchParams] = useSearchParams();
  useEffect(() => {
    apiGet("/sessions")
      .then((s) => setSessions(s as SessionMeta[]))
      .catch(() => setSessions([]));
  }, []);

  useEffect(() => {
    const fromState = (location.state as { sessionId?: string } | null)?.sessionId;
    const fromQuery = searchParams.get("session");
    const id = fromQuery || fromState || "";
    if (id) setPick(id);
  }, [location.state, searchParams]);

  useEffect(() => {
    if (!pick) return;
    setErr(null);
    apiPost("/compare/start", { session_id: pick })
      .then((res) => {
        const cmp = (res as { compare?: LivePayload }).compare;
        if (cmp?.waveform) setSavedSnap(cmp);
      })
      .catch((e) => {
        setErr(e instanceof Error ? e.message : "Compare start failed");
      });
  }, [pick]);

  const startCompare = async () => {
    if (!pick) return;
    setErr(null);
    try {
      const res = await apiPost("/compare/start", { session_id: pick });
      const cmp = (res as { compare?: LivePayload }).compare;
      if (cmp?.waveform) setSavedSnap(cmp);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Compare start failed");
    }
  };

  const stopCompare = () => apiPost("/compare/stop");

  const livePayload = {
    ...data,
    bands: data.bands,
    waveform: data.waveform,
    psd: data.psd,
    enabled_bands: enabled,
  };

  const savedPayload = {
    ...(saved ?? {}),
    bands: saved?.bands,
    waveform: saved?.waveform,
    psd: saved?.psd,
    enabled_bands: enabled,
  };

  return (
    <div className="page compare-page">
      <header className="compare-header">
        <div>
          <h1>Subject compare</h1>
          <p className="subtitle">Saved recording on the left · live subject on the right</p>
        </div>
        <Link to="/" className="btn ghost">
          Back to dashboard
        </Link>
      </header>

      {backendOnline === false && (
        <div className="backend-offline-banner">
          <strong>Backend offline</strong> — run <code>npm start</code> in neuro-project
        </div>
      )}

      {err && <div className="banner banner-err">{err}</div>}

      <motionControls
        sessions={sessions}
        pick={pick}
        onPick={setPick}
        onStart={startCompare}
        onStop={stopCompare}
        compareActive={Boolean(status?.compare_playback_active)}
      />

      <div className="compare-panes">
        <section className="compare-pane saved-pane">
          <h2>Saved subject</h2>
          <p className="pane-meta">
            {saved?.participant ?? "—"} · session {(saved?.session_id ?? pick) || "none"}
          </p>
          {saved?.waveform?.filtered?.length ? (
            <>
              <LiveBiosignalChart data={savedPayload} mode="filtered" height={220} />
              <BandCards data={savedPayload} showToggles={false} />
              <SpectrumChart data={savedPayload} height={160} />
            </>
          ) : (
            <p className="muted">Loading saved session… pick a session if none is playing.</p>
          )}
        </section>

        <section className="compare-pane live-pane">
          <h2>Live subject</h2>
          <p className="pane-meta">
            {status?.demo_mode ? "Demo / simulation" : status?.esp32_connected ? "Hardware" : "Not connected"}
          </p>
          {hasSignal ? (
            <>
              <LiveBiosignalChart data={livePayload} mode="filtered" height={220} />
              <BandCards data={livePayload} showToggles={false} />
              <SpectrumChart data={livePayload} height={160} />
            </>
          ) : (
            <p className="muted">Connect hardware or start demo on the dashboard.</p>
          )}
        </section>
      </div>

      {saved?.bands && data.bands && (
        <div className="card compare-summary">
          <h3>Band power — saved vs live</h3>
          <BandCompareChart live={livePayload} saved={savedPayload} enabled={enabled} />
        </div>
      )}
    </div>
  );
}

function motionControls({
  sessions,
  pick,
  onPick,
  onStart,
  onStop,
  compareActive,
}: {
  sessions: SessionMeta[];
  pick: string;
  onPick: (v: string) => void;
  onStart: () => void;
  onStop: () => void;
  compareActive: boolean;
}) {
  return (
    <div className="card compare-controls">
      <label className="field">
        <span>Saved session</span>
        <select value={pick} onChange={(e) => onPick(e.target.value)}>
          <option value="">Select…</option>
          {sessions.map((s) => (
            <option key={s.session_id} value={s.session_id}>
              {s.participant_alias || s.session_id} ({s.sample_count ?? 0} samples)
            </option>
          ))}
        </select>
      </label>
      <motionActions onStart={onStart} onStop={onStop} compareActive={compareActive} disabled={!pick} />
    </div>
  );
}

function motionActions({
  onStart,
  onStop,
  compareActive,
  disabled,
}: {
  onStart: () => void;
  onStop: () => void;
  compareActive: boolean;
  disabled: boolean;
}) {
  return (
    <div className="btn-row">
      <button type="button" className="btn primary" disabled={disabled} onClick={onStart}>
        Start compare playback
      </button>
      <button type="button" className="btn ghost" disabled={!compareActive} onClick={onStop}>
        Stop
      </button>
    </div>
  );
}