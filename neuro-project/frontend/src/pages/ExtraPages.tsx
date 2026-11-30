import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { API_BASE, apiUrl } from "../hooks/apiClient";
import { apiGet, apiPost } from "../hooks/useLiveStream";

type SessionMeta = {
  session_id: string;
  participant_alias?: string;
  sample_count?: number;
  experiment_protocol?: string;
  started_at?: string;
};

export function DatasetPage() {
  const [sessions, setSessions] = useState<SessionMeta[]>([]);

  const reload = () => apiGet("/sessions").then((s) => setSessions(s as SessionMeta[]));

  useEffect(() => {
    reload();
  }, []);

  return (
    <div className="page">
      <h1>Dataset</h1>
      <p>Sessions stored on this PC under <code>neuro-project/data/raw/</code></p>
      <p className="muted">Recorded CSVs include voltage and optional labels for ML training (BLINK, EYES_OPEN, etc.).</p>
      <table className="session-table">
        <thead>
          <tr>
            <th>Subject</th>
            <th>Session</th>
            <th>Samples</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {sessions.map((s) => (
            <tr key={s.session_id}>
              <td>{s.participant_alias || "anonymous"}</td>
              <td>
                <code>{s.session_id}</code>
              </td>
              <td>{s.sample_count ?? 0}</td>
              <td className="session-actions">
                <a className="btn-link" href={apiUrl(`/sessions/${s.session_id}/download`)} download>
                  Download
                </a>
                <button
                  type="button"
                  className="btn-link"
                  onClick={() =>
                    apiPost("/playback/load", { session_id: s.session_id }).then(() =>
                      alert("Playback loaded — open Dashboard to view")
                    )
                  }
                >
                  Play on dashboard
                </button>
                <Link className="btn-link" to={`/compare`} state={{ sessionId: s.session_id }}>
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