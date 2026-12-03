import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import type { LivePayload } from "../types";
import { formatDuration, formatSessionWhen, type SessionMeta } from "../lib/sessions";
import { apiGet, apiPost, useLiveStream } from "../hooks/useLiveStream";
import { BandCards, BandCompareChart } from "../components/Panels";
import { LiveBiosignalChart, SpectrumChart } from "../components/Charts";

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
  const [manualPick, setManualPick] = useState(false);
  const [refDisclaimer, setRefDisclaimer] = useState<string | null>(null);

  const reloadSessions = () => {
    setErr(null);
    return apiGet("/sessions/training", 20000)
      .then((s) => setSessions(s as SessionMeta[]))
      .catch((e) => {
        setSessions([]);
        setErr(e instanceof Error ? e.message : "Could not load session list");
      });
  };

  useEffect(() => {
    reloadSessions();
    apiGet("/reference-cases")
      .then((r) => setRefDisclaimer((r as { disclaimer?: string }).disclaimer ?? null))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (manualPick) return;
    const fromState = (location.state as { sessionId?: string } | null)?.sessionId;
    const fromQuery = searchParams.get("session");
    const id = fromQuery || fromState || "";
    if (id) setPick(id);
  }, [location.state, searchParams, manualPick]);

  useEffect(() => {
    if (!pick) {
      setSavedSnap(null);
      return;
    }
    setErr(null);
    apiPost("/compare/start", { session_id: pick })
      .then((res) => {
        const cmp = (res as { compare?: LivePayload }).compare;
        if (cmp?.waveform) setSavedSnap(cmp);
      })
      .catch((e) => {
        setErr(e instanceof Error ? e.message : "Compare start failed");
        setSavedSnap(null);
      });
  }, [pick]);

  const stopCompare = () => {
    apiPost("/compare/stop");
    setSavedSnap(null);
  };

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

  const pickedMeta = sessions.find((s) => s.session_id === pick);

  return (
    <div className="page compare-page">
      <header className="compare-header">
        <div>
          <h1>Subject compare</h1>
          <p className="subtitle">Saved recording or reference case on the left · live subject on the right</p>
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
      {refDisclaimer && (
        <p className="hint reference-disclaimer">{refDisclaimer}</p>
      )}

      <div className="compare-panes">
        <section className="compare-pane saved-pane">
          <h2>Saved recording (dataset)</h2>
          <SavedDatasetPicker
            sessions={sessions}
            pick={pick}
            onPick={(id) => {
              setManualPick(true);
              setPick(id);
            }}
            onRefresh={reloadSessions}
          />
          {pickedMeta && (
            <p className="pane-meta compare-dataset-meta">
              {pickedMeta.participant_alias || "Anonymous"} · {formatSessionWhen(pickedMeta.started_at)} ·{" "}
              {formatDuration(pickedMeta.duration_seconds, pickedMeta.sample_count)} · {pickedMeta.sample_count ?? 0}{" "}
              samples
            </p>
          )}
          {pick && (
            <div className="btn-row compare-pane-actions">
              <button type="button" className="btn ghost" onClick={stopCompare}>
                Stop saved playback
              </button>
            </div>
          )}
          {saved?.waveform?.filtered?.length || saved?.waveform?.raw?.length ? (
            <>
              <LiveBiosignalChart data={savedPayload} mode="filtered" height={220} />
              <BandCards data={savedPayload} showToggles={false} />
              <SpectrumChart data={savedPayload} height={160} />
            </>
          ) : pick ? (
            <p className="muted">Loading selected recording…</p>
          ) : (
            <p className="muted">Choose a session from your dataset above (same files as Dashboard recordings).</p>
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
            <p className="muted">
              Connect hardware or start demo on the <Link to="/">dashboard</Link>.
            </p>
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

function SavedDatasetPicker({
  sessions,
  pick,
  onPick,
  onRefresh,
}: {
  sessions: SessionMeta[];
  pick: string;
  onPick: (id: string) => void;
  onRefresh: () => void;
}) {
  const reference = sessions.filter((s) => s.is_reference);
  const recorded = sessions.filter((s) => !s.is_reference);

  return (
    <div className="compare-dataset-picker card inset">
      <label className="field">
        <span>Choose from dataset</span>
        <select value={pick} onChange={(e) => onPick(e.target.value)}>
          <option value="">Select a session or reference case…</option>
          {reference.length > 0 && (
            <optgroup label="Reference cases (educational)">
              {reference.map((s) => (
                <option key={s.session_id} value={s.session_id}>
                  {s.reference_title || s.participant_alias} · {s.reference_category} · {s.sample_count ?? 0} samples
                </option>
              ))}
            </optgroup>
          )}
          {recorded.length > 0 && (
            <optgroup label="Your recordings">
              {recorded.map((s) => (
                <option key={s.session_id} value={s.session_id}>
                  {s.participant_alias || "Anonymous"} · {formatSessionWhen(s.started_at)} · {s.sample_count ?? 0} samples
                </option>
              ))}
            </optgroup>
          )}
        </select>
      </label>
      <div className="btn-row">
        <button type="button" className="btn ghost" onClick={onRefresh}>
          Refresh list
        </button>
        <Link to="/dataset" className="btn ghost">
          Open dataset
        </Link>
        <Link to="/model" className="btn ghost">
          Model page
        </Link>
      </div>
      {!sessions.length && (
        <p className="hint">No files yet — record on the Dashboard (saved under neuro-project/data/raw/).</p>
      )}
    </div>
  );
}