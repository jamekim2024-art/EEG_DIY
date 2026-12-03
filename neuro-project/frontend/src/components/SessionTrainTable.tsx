import { Link, useNavigate } from "react-router-dom";
import { apiUrl } from "../hooks/apiClient";
import { formatDuration, formatSessionWhen, type SessionMeta } from "../lib/sessions";

const CLASS_LABELS = ["", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"];

export type SessionTrainRow = SessionMeta & {
  label_counts?: Record<string, number>;
};

type Props = {
  sessions: SessionTrainRow[];
  selected: Record<string, boolean>;
  labels: Record<string, string>;
  training?: boolean;
  showActions?: boolean;
  onToggle: (id: string, on: boolean) => void;
  onSelectAll: (on: boolean) => void;
  onLabel: (id: string, label: string) => void;
  onTrain?: () => void;
};

export function SessionTrainTable({
  sessions,
  selected,
  labels,
  training = false,
  showActions = true,
  onToggle,
  onSelectAll,
  onLabel,
  onTrain,
}: Props) {
  const navigate = useNavigate();
  const ids = sessions.filter((s) => selected[s.session_id]).map((s) => s.session_id);

  return (
    <>
      <div className="dataset-toolbar">
        <button type="button" className="btn ghost" onClick={() => onSelectAll(true)}>
          Select all
        </button>
        <button type="button" className="btn ghost" onClick={() => onSelectAll(false)}>
          Clear selection
        </button>
        {onTrain && (
          <button type="button" className="btn primary" disabled={training || !ids.length} onClick={onTrain}>
            {training ? "Training…" : `Train selected (${ids.length})`}
          </button>
        )}
      </div>

      <div className="table-scroll session-table-scroll">
      <table className="session-table">
        <thead>
          <tr>
            <th />
            <th>Subject</th>
            <th>Session</th>
            <th>When</th>
            <th>Samples</th>
            <th>Labeled</th>
            <th>Fallback label</th>
            {showActions && <th>Actions</th>}
          </tr>
        </thead>
        <tbody>
          {sessions.map((s) => (
            <tr key={s.session_id}>
              <td data-label="Select">
                <input
                  type="checkbox"
                  aria-label={`Select ${s.participant_alias || s.session_id}`}
                  checked={Boolean(selected[s.session_id])}
                  onChange={(e) => onToggle(s.session_id, e.target.checked)}
                />
              </td>
              <td data-label="Subject">
                {s.participant_alias || "anonymous"}
                {s.is_reference && (
                  <span className="pill pill-reference" title="Educational synthetic profile — not clinical data">
                    Reference
                  </span>
                )}
              </td>
              <td data-label="Session">
                <code>{s.session_id}</code>
                {s.reference_category && <span className="hint"> ({s.reference_category})</span>}
              </td>
              <td data-label="When">{s.is_reference ? "Bundled library" : formatSessionWhen(s.started_at)}</td>
              <td data-label="Samples">
                {s.sample_count ?? 0}
                <span className="hint"> ({formatDuration(s.duration_seconds, s.sample_count, s.sampling_rate)})</span>
              </td>
              <td data-label="Labeled">{s.labeled_rows ?? "—"}</td>
              <td data-label="Fallback label">
                <select
                  value={labels[s.session_id] ?? ""}
                  onChange={(e) => onLabel(s.session_id, e.target.value)}
                >
                  {CLASS_LABELS.map((lb) => (
                    <option key={lb || "none"} value={lb}>
                      {lb || "From CSV labels"}
                    </option>
                  ))}
                </select>
              </td>
              {showActions && (
                <td className="session-actions" data-label="Actions">
                  <a className="btn-link" href={apiUrl(`/sessions/${s.session_id}/download/csv`)} download>
                    Export CSV
                  </a>
                  <button
                    type="button"
                    className="btn-link"
                    onClick={() => navigate(`/?playback=${encodeURIComponent(s.session_id)}`)}
                  >
                    Play
                  </button>
                  <Link className="btn-link" to={`/compare?session=${s.session_id}`}>
                    Compare
                  </Link>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      {!sessions.length && <p className="muted">No sessions yet. Record from the Dashboard.</p>}
    </>
  );
}

export function buildLabelPayload(
  ids: string[],
  labels: Record<string, string>,
  extra?: Record<string, string>
): Record<string, string> {
  const out: Record<string, string> = { ...extra };
  ids.forEach((id) => {
    const lb = labels[id];
    if (lb) out[id] = lb;
  });
  return out;
}