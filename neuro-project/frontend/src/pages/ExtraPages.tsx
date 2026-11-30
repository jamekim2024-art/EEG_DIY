import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { API_BASE, apiUrl } from "../hooks/apiClient";
import { apiGet, apiPost } from "../hooks/useLiveStream";

const CLASS_LABELS = ["", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"];

type SessionMeta = {
  session_id: string;
  participant_alias?: string;
  sample_count?: number;
  experiment_protocol?: string;
  started_at?: string;
};

export function DatasetPage() {
  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [training, setTraining] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const navigate = useNavigate();

  const reload = () => apiGet("/sessions").then((s) => setSessions(s as SessionMeta[]));

  useEffect(() => {
    reload();
  }, []);

  const toggleAll = (on: boolean) => {
    const next: Record<string, boolean> = {};
    sessions.forEach((s) => {
      next[s.session_id] = on;
    });
    setSelected(next);
  };

  const ids = sessions.filter((s) => selected[s.session_id]).map((s) => s.session_id);
  const labelPayload: Record<string, string> = {};
  ids.forEach((id) => {
    const lb = labels[id];
    if (lb) labelPayload[id] = lb;
  });

  async function trainSelected() {
    if (!ids.length) {
      setMsg("Select at least one session.");
      return;
    }
    setTraining(true);
    setMsg(null);
    try {
      const res = (await apiPost(
        "/models/train",
        { session_ids: ids, labels: labelPayload, allow_synthetic: false },
        120000
      )) as {
        metadata?: { data_source?: string };
      };
      setMsg(`Training complete (source: ${res.metadata?.data_source ?? "unknown"})`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Training failed");
    } finally {
      setTraining(false);
    }
  }

  function playOnDashboard(sessionId: string) {
    navigate(`/?playback=${encodeURIComponent(sessionId)}`);
  }

  return (
    <div className="page">
      <h1>Dataset</h1>
      <p>
        Sessions on this PC: <code>neuro-project/data/raw/</code>
      </p>
      <p className="muted">Use row labels for unlabeled files, then train on selected sessions.</p>

      {msg && <div className="banner banner-info">{msg}</div>}

      <div className="dataset-toolbar">
        <button type="button" className="btn ghost" onClick={() => toggleAll(true)}>
          Select all
        </button>
        <button type="button" className="btn ghost" onClick={() => toggleAll(false)}>
          Clear selection
        </button>
        <button type="button" className="btn primary" disabled={training || !ids.length} onClick={trainSelected}>
          {training ? "Training…" : `Train selected (${ids.length})`}
        </button>
        <Link to="/model" className="btn ghost">
          Model page
        </Link>
      </div>

      <table className="session-table">
        <thead>
          <tr>
            <th />
            <th>Subject</th>
            <th>Session</th>
            <th>Samples</th>
            <th>Fallback label</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {sessions.map((s) => (
            <tr key={s.session_id}>
              <td>
                <input
                  type="checkbox"
                  checked={Boolean(selected[s.session_id])}
                  onChange={(e) => setSelected((p) => ({ ...p, [s.session_id]: e.target.checked }))}
                />
              </td>
              <td>{s.participant_alias || "anonymous"}</td>
              <td>
                <code>{s.session_id}</code>
              </td>
              <td>{s.sample_count ?? 0}</td>
              <td>
                <select
                  value={labels[s.session_id] ?? ""}
                  onChange={(e) => setLabels((p) => ({ ...p, [s.session_id]: e.target.value }))}
                >
                  {CLASS_LABELS.map((lb) => (
                    <option key={lb || "none"} value={lb}>
                      {lb || "From CSV labels"}
                    </option>
                  ))}
                </select>
              </td>
              <td className="session-actions">
                <a className="btn-link" href={apiUrl(`/sessions/${s.session_id}/download/csv`)} download>
                  Download
                </a>
                <button type="button" className="btn-link" onClick={() => playOnDashboard(s.session_id)}>
                  Play on dashboard
                </button>
                <Link className="btn-link" to={`/compare?session=${s.session_id}`}>
                  Compare
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!sessions.length && <p className="muted">No sessions yet. Start recording from the dashboard sidebar.</p>}
      <p className="hint">API: {API_BASE}</p>
    </div>
  );
}

export function ResearchPage() {
  return (
    <div className="page prose">
      <h1>Research Overview</h1>
      <h2>Research Question</h2>
      <p>
        Can a low-cost biopotential acquisition platform distinguish controlled physiological/experimental states using
        spectral features and machine learning?
      </p>
      <h2>Limitations</h2>
      <ul>
        <li>AD8232 + ADS1015 is not medically validated EEG hardware.</li>
        <li>Five bands (delta–gamma) are experimental biosignal spectral features.</li>
        <li>Gamma is sensitive to muscle and electrical noise.</li>
        <li>Not a medical device — educational prototype only.</li>
      </ul>
      <h2>Future Hardware</h2>
      <p>Architecture supports replacing SerialADS1015Source with ADS1299Source without rewriting the full stack.</p>
    </div>
  );
}