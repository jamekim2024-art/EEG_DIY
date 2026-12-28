import { useState } from "react";
import { apiUrl } from "../hooks/apiClient";
import { apiDelete, apiGet, apiPatch } from "../hooks/useLiveStream";
import { formatDuration, formatSessionWhen, formatSource, type SessionMeta } from "../lib/sessions";
import type { ExperimentSummaryDoc } from "../types";
import { ExperimentResultsTable } from "./ExperimentResults";

type Props = {
  sessions: SessionMeta[];
  selectedIds: string[];
  onChanged: () => void;
  onMessage: (text: string, type: "ok" | "err" | "info") => void;
};

/** Rename / annotate / export / delete recordings and view their trial results. */
export function SessionManager({ sessions, selectedIds, onChanged, onMessage }: Props) {
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState({ participant_alias: "", notes: "" });
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<{ id: string; doc: ExperimentSummaryDoc | null; error?: string } | null>(null);

  function startEdit(s: SessionMeta) {
    setEditing(s.session_id);
    setDraft({ participant_alias: s.participant_alias ?? "", notes: s.notes ?? "" });
  }

  async function saveEdit(id: string) {
    setBusy(true);
    try {
      const old = sessions.find((s) => s.session_id === id);
      // Old recordings may hold an alias that is not a code; notes can still be edited.
      const { participant_alias, notes } = draft;
      await apiPatch(
        `/sessions/${encodeURIComponent(id)}`,
        participant_alias === (old?.participant_alias ?? "") ? { notes } : { participant_alias, notes }
      );
      onMessage(`Session ${id} updated`, "ok");
      setEditing(null);
      onChanged();
    } catch (e) {
      onMessage(e instanceof Error ? e.message : "Update failed", "err");
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    if (!window.confirm(`Delete session ${id}? The CSV and metadata are removed from data/raw permanently.`)) return;
    setBusy(true);
    try {
      await apiDelete(`/sessions/${encodeURIComponent(id)}`);
      onMessage(`Session ${id} deleted`, "ok");
      if (summary?.id === id) setSummary(null);
      onChanged();
    } catch (e) {
      onMessage(e instanceof Error ? e.message : "Delete failed", "err");
    } finally {
      setBusy(false);
    }
  }

  async function showSummary(id: string) {
    if (summary?.id === id) {
      setSummary(null);
      return;
    }
    try {
      setSummary({ id, doc: (await apiGet(`/sessions/${encodeURIComponent(id)}/summary`)) as ExperimentSummaryDoc });
    } catch {
      setSummary({ id, doc: null, error: "No guided-experiment results for this session (manual recording)." });
    }
  }

  function exportZip(ids: string[]) {
    if (!ids.length) return;
    const a = document.createElement("a");
    a.href = apiUrl(`/sessions/export?ids=${ids.map(encodeURIComponent).join(",")}`);
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  if (!sessions.length) {
    return (
      <p className="muted empty-state">
        No recordings yet. Start a recording or a guided experiment from the Dashboard sidebar.
      </p>
    );
  }

  return (
    <>
      <div className="dataset-toolbar">
        <button type="button" className="btn secondary" disabled={!selectedIds.length} onClick={() => exportZip(selectedIds)}>
          Export selected as ZIP ({selectedIds.length})
        </button>
      </div>
      <div className="table-scroll">
        <table className="session-table">
          <caption className="sr-only">Recorded sessions</caption>
          <thead>
            <tr>
              <th scope="col">Participant</th>
              <th scope="col">Notes</th>
              <th scope="col">Protocol</th>
              <th scope="col">Source</th>
              <th scope="col">When</th>
              <th scope="col">Length</th>
              <th scope="col">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => {
              const isEditing = editing === s.session_id;
              return (
                <tr key={s.session_id}>
                  <td>
                    {isEditing ? (
                      <input
                        aria-label="Participant code"
                        maxLength={64}
                        value={draft.participant_alias}
                        onChange={(e) => setDraft((d) => ({ ...d, participant_alias: e.target.value }))}
                      />
                    ) : (
                      <>
                        {s.participant_alias || "anonymous"}
                        <div className="hint mono">{s.session_id}</div>
                      </>
                    )}
                  </td>
                  <td>
                    {isEditing ? (
                      <input
                        aria-label="Notes"
                        maxLength={500}
                        value={draft.notes}
                        onChange={(e) => setDraft((d) => ({ ...d, notes: e.target.value }))}
                      />
                    ) : (
                      s.notes || <span className="muted">—</span>
                    )}
                  </td>
                  <td>{s.experiment_protocol ?? "manual"}</td>
                  <td>
                    <span className={s.signal_source === "ads1015" ? "" : "source-warn"}>
                      {formatSource(s.signal_source)}
                    </span>
                    {s.warnings?.map((w) => (
                      <div key={`${w.type}-${w.period_samples}`} className="hint source-warn">
                        {w.message ?? w.type}
                      </div>
                    ))}
                  </td>
                  <td>{formatSessionWhen(s.started_at)}</td>
                  <td>{formatDuration(s.duration_seconds, s.sample_count, s.sampling_rate)}</td>
                  <td>
                    <div className="session-actions">
                      {isEditing ? (
                        <>
                          <button type="button" className="btn primary" disabled={busy} onClick={() => saveEdit(s.session_id)}>
                            Save
                          </button>
                          <button type="button" className="btn ghost" onClick={() => setEditing(null)}>
                            Cancel
                          </button>
                        </>
                      ) : (
                        <>
                          <button type="button" className="btn ghost" onClick={() => startEdit(s)}>
                            Edit
                          </button>
                          <button
                            type="button"
                            className="btn ghost"
                            aria-expanded={summary?.id === s.session_id}
                            onClick={() => showSummary(s.session_id)}
                          >
                            Results
                          </button>
                          <button type="button" className="btn ghost" onClick={() => exportZip([s.session_id])}>
                            ZIP
                          </button>
                          <button type="button" className="btn ghost danger" disabled={busy} onClick={() => remove(s.session_id)}>
                            Delete
                          </button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {summary && (
        <div className="card experiment-results" aria-live="polite">
          <h3 className="card-title">Trial results · {summary.id}</h3>
          {summary.doc ? <ExperimentResultsTable doc={summary.doc} /> : <p className="muted">{summary.error}</p>}
        </div>
      )}
    </>
  );
}
