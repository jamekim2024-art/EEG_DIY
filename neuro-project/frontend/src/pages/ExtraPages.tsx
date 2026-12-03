import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { buildLabelPayload, SessionTrainTable, type SessionTrainRow } from "../components/SessionTrainTable";
import { SessionManager } from "../components/SessionManager";
import { apiGet, apiPost } from "../hooks/useLiveStream";

export function DatasetPage() {
  const [sessions, setSessions] = useState<SessionTrainRow[]>([]);
  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [training, setTraining] = useState(false);
  const [msg, setMsg] = useState<{ text: string; type: "ok" | "err" | "info" } | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      let list: SessionTrainRow[];
      list = (await apiGet("/sessions/training", 20000)) as SessionTrainRow[];
      setSessions(list);
      setSelected((prev) => {
        const sel: Record<string, boolean> = {};
        list.forEach((s) => {
          sel[s.session_id] = prev[s.session_id] ?? true;
        });
        return sel;
      });
      setLoadError(null);
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : "Could not load sessions");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  const toggleAll = (on: boolean) => {
    const next: Record<string, boolean> = {};
    sessions.forEach((s) => {
      next[s.session_id] = on;
    });
    setSelected(next);
  };

  const selectReferenceCases = () => {
    setSelected((prev) => {
      const next = { ...prev };
      sessions.forEach((s) => {
        if (s.is_reference) next[s.session_id] = true;
      });
      return next;
    });
    setMsg({ text: "Selected all bundled reference cases for training/compare.", type: "info" });
  };

  const ids = sessions.filter((s) => selected[s.session_id]).map((s) => s.session_id);

  async function trainSelected() {
    if (!ids.length) {
      setMsg({ text: "Select at least one session.", type: "info" });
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
      setMsg({ text: `Training complete (source: ${res.metadata?.data_source ?? "unknown"})`, type: "ok" });
    } catch (e) {
      setMsg({ text: e instanceof Error ? e.message : "Training failed", type: "err" });
    } finally {
      setTraining(false);
    }
  }

  return (
    <div className="page">
      <h1>Dataset</h1>
      <p>
        Sessions on this PC: <code>neuro-project/data/raw/</code> · bundled reference profiles:{" "}
        <code>neuro-project/data/reference/</code>
      </p>
      <p className="muted reference-disclaimer">
        Reference cases (autism-style patterns, ADHD, anxiety, sleep deprivation, and more) are synthetic teaching
        data — not real patient recordings and not for diagnosis. Select them with your own sessions to train the
        classifier or open <Link to="/compare">Compare</Link> against a live subject.
      </p>
      <p className="muted">Select sessions, set fallback labels if needed, then train or export them.</p>

      {msg && (
        <div className={`banner ${msg.type === "err" ? "banner-err" : "banner-info"}`} role={msg.type === "err" ? "alert" : "status"}>
          {msg.text}
          <button type="button" aria-label="Dismiss message" onClick={() => setMsg(null)}>
            ×
          </button>
        </div>
      )}

      {loadError ? (
        <div className="banner banner-err" role="alert">
          {loadError}{" "}
          <button type="button" className="btn secondary" onClick={() => reload()}>
            Retry
          </button>
        </div>
      ) : (
        <>
          {loading && (
            <p className="muted" aria-busy="true">
              Loading session list…
            </p>
          )}
          <section className="card" aria-labelledby="train-heading">
            <h2 id="train-heading" className="card-title">
              Train on recordings
            </h2>
            <div className="btn-row dataset-ref-actions">
              <button type="button" className="btn ghost" onClick={selectReferenceCases}>
                Select reference cases
              </button>
            </div>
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
          </section>

          <section className="card" aria-labelledby="manage-heading">
            <h2 id="manage-heading" className="card-title">
              Manage sessions
            </h2>
            <SessionManager
              sessions={sessions}
              selectedIds={ids}
              onChanged={reload}
              onMessage={(text, type) => setMsg({ text, type })}
            />
          </section>
        </>
      )}

      <Link to="/model" className="btn ghost">
        Model metrics
      </Link>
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