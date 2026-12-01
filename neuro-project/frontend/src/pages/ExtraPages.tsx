import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { API_BASE } from "../hooks/apiClient";
import { buildLabelPayload, SessionTrainTable, type SessionTrainRow } from "../components/SessionTrainTable";
import { apiGet, apiPost } from "../hooks/useLiveStream";

export function DatasetPage() {
  const [sessions, setSessions] = useState<SessionTrainRow[]>([]);
  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [training, setTraining] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const reload = () =>
    apiGet("/sessions/training")
      .then((rows) => {
        const list = rows as SessionTrainRow[];
        setSessions(list);
        const sel: Record<string, boolean> = {};
        list.forEach((s) => {
          sel[s.session_id] = true;
        });
        setSelected(sel);
      })
      .catch(() => apiGet("/sessions").then((s) => setSessions(s as SessionTrainRow[])));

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
        { session_ids: ids, labels: buildLabelPayload(ids, labels), allow_synthetic: false },
        120000
      )) as { metadata?: { data_source?: string } };
      setMsg(`Training complete (source: ${res.metadata?.data_source ?? "unknown"})`);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Training failed");
    } finally {
      setTraining(false);
    }
  }

  return (
    <div className="page">
      <h1>Dataset</h1>
      <p>
        Sessions on this PC: <code>neuro-project/data/raw/</code>
      </p>
      <p className="muted">Select sessions, set fallback labels if needed, then train. Same table as the Model page.</p>

      {msg && <div className="banner banner-info">{msg}</div>}

      <div className="card">
        <SessionTrainTable
          sessions={sessions}
          selected={selected}
          labels={labels}
          training={training}
          onToggle={(id, on) => setSelected((p) => ({ ...p, [id]: on }))}
          onSelectAll={toggleAll}
          onLabel={(id, lb) => setLabels((p) => ({ ...p, [id]: lb }))}
          onTrain={trainSelected}
        />
      </div>

      <Link to="/model" className="btn ghost">
        Model metrics
      </Link>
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