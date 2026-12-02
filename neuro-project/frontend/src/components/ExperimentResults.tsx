import { useEffect, useState } from "react";
import { apiGet } from "../hooks/useLiveStream";
import type { ExperimentSummaryDoc } from "../types";

const BANDS = ["delta", "theta", "alpha", "beta", "gamma"];

function pct(v: number | null | undefined) {
  return v == null ? "—" : `${Math.round(v * 100)}%`;
}

/** Per-condition results table for one experiment summary document. */
export function ExperimentResultsTable({ doc }: { doc: ExperimentSummaryDoc }) {
  const conditions = Object.entries(doc.summary.conditions);
  if (!conditions.length) {
    return <p className="muted">No completed trials yet.</p>;
  }
  return (
    <div className="table-scroll">
      <table className="session-table results-table">
        <caption className="sr-only">Experiment results by condition</caption>
        <thead>
          <tr>
            <th scope="col">Condition</th>
            <th scope="col">Trials</th>
            {BANDS.map((b) => (
              <th scope="col" key={b}>
                {b[0].toUpperCase() + b.slice(1)} rel.
              </th>
            ))}
            <th scope="col">Classifier agreed</th>
            <th scope="col">Artifacts</th>
          </tr>
        </thead>
        <tbody>
          {conditions.map(([cond, row]) => (
            <tr key={cond}>
              <th scope="row">{cond.replace(/_/g, " ")}</th>
              <td>{row.trials}</td>
              {BANDS.map((b) => (
                <td key={b}>{pct(row.mean_relative_bands[b])}</td>
              ))}
              <td>{pct(row.prediction_accuracy)}</td>
              <td>{pct(row.mean_artifact_fraction)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">
        Band values are mean relative power during the task. Classifier agreement counts only
        real class votes (not “no model” or “uncertain”): {pct(doc.summary.overall_prediction_accuracy)} over{" "}
        {doc.summary.total_trials} trials.
      </p>
    </div>
  );
}

/**
 * Results of the running or most recent guided experiment. Refetches whenever the
 * completed-trial count changes or the experiment stops.
 */
export function ExperimentResults({ active, trialsCompleted }: { active: boolean; trialsCompleted: number }) {
  const [doc, setDoc] = useState<ExperimentSummaryDoc | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    apiGet("/experiment/summary")
      .then((d) => {
        if (!cancelled) {
          setDoc(d as ExperimentSummaryDoc);
          setError(null);
        }
      })
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : "Could not load results"));
    return () => {
      cancelled = true;
    };
  }, [active, trialsCompleted]);

  if (error) return <p className="muted">Results unavailable: {error}</p>;
  if (!doc || doc.status === "none") return null;
  return (
    <div className="experiment-results">
      <h4 className="card-subtitle">
        {doc.status === "running" ? "Results so far" : `Results (${doc.status === "done" ? "completed" : "stopped early"})`}
        {doc.session_id ? <span className="muted"> · session {doc.session_id}</span> : null}
      </h4>
      <ExperimentResultsTable doc={doc} />
    </div>
  );
}
