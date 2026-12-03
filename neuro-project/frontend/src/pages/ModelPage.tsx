import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { apiDelete, apiGet, apiPost } from "../hooks/useLiveStream";
import {
  exportSessionToDownloads,
  PROJECT_RECORDINGS_PATH,
  formatDuration,
  formatLabelSummary,
  formatSessionWhen,
  type SessionMeta,
} from "../lib/sessions";
import { buildLabelPayload, SessionTrainTable, type SessionTrainRow } from "../components/SessionTrainTable";
import type { HistoryEntry, ModelMetadata, ModelMetrics, ModelsResponse } from "../types/model";
import { describeResult, trainInBackground, type TrainStatus } from "../lib/training";

const CLASS_LABELS = ["", "BLINK", "EYES_OPEN", "EYES_CLOSED", "REST"];

type TrainSessionRow = SessionMeta;

function fmtPct(v?: number) {
  if (v === undefined || Number.isNaN(v)) return "—";
  return `${Math.round(v * 1000) / 10}%`;
}

function fmtDate(iso?: string) {
  return formatSessionWhen(iso);
}

function modelLabel(key: string) {
  return key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function ConfusionMatrix({ matrix, labels }: { matrix: number[][]; labels: string[] }) {
  if (!matrix.length) return null;
  const max = Math.max(...matrix.flat(), 1);
  return (
    <div className="cm-wrap">
      <table className="cm-table">
        <thead>
          <tr>
            <th />
            {labels.map((l) => (
              <th key={l}>{l.replace(/_/g, " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={labels[i] ?? i}>
              <th>{labels[i]?.replace(/_/g, " ") ?? `Class ${i}`}</th>
              {row.map((cell, j) => (
                <td
                  key={j}
                  className="cm-cell"
                  style={{ background: `rgba(59, 130, 246, ${0.12 + (cell / max) * 0.55})` }}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">Rows = actual class · Columns = predicted class</p>
    </div>
  );
}

function MetricTile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="metric-tile">
      <span className="metric-label">{label}</span>
      <span className="metric-value">{value}</span>
      {sub && <span className="metric-sub">{sub}</span>}
    </div>
  );
}

function ModelComparison({ allModels }: { allModels: Record<string, ModelMetrics> }) {
  const entries = Object.entries(allModels);
  if (!entries.length) return null;
  const best = entries.reduce((a, b) =>
    (b[1].balanced_accuracy_cv ?? 0) > (a[1].balanced_accuracy_cv ?? 0) ? b : a
  )[0];

  return (
    <div className="card">
      <h3 className="card-title">Model comparison</h3>
      <p className="hint">Selected by highest cross-validated balanced accuracy.</p>
      <div className="model-table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Model</th>
              <th>Balanced acc (CV)</th>
              <th>Accuracy (CV)</th>
              <th>F1 macro (CV)</th>
            </tr>
          </thead>
          <tbody>
            {entries.map(([name, m]) => (
              <tr key={name} className={name === best ? "row-selected" : undefined}>
                <td>
                  {modelLabel(name)}
                  {name === best && <span className="badge-best">Selected</span>}
                </td>
                <td>{fmtPct(m.balanced_accuracy_cv)}</td>
                <td>{fmtPct(m.accuracy_cv ?? m.accuracy_train)}</td>
                <td>{fmtPct(m.f1_macro_cv ?? m.f1_macro_train)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ModelPage() {
  const navigate = useNavigate();
  const [data, setData] = useState<ModelsResponse | null>(null);
  const [sessions, setSessions] = useState<TrainSessionRow[]>([]);
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [focused, setFocused] = useState<TrainSessionRow | null>(null);
  const [fallbackLabel, setFallbackLabel] = useState("");
  const [trainSelected, setTrainSelected] = useState<Record<string, boolean>>({});
  const [trainLabels, setTrainLabels] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [training, setTraining] = useState(false);
  const [message, setMessage] = useState<{ text: string; type: "ok" | "err" | "info" } | null>(null);
  const [progress, setProgress] = useState<TrainStatus | null>(null);
  const [history, setHistory] = useState<HistoryEntry[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    let modelErr: string | null = null;
    try {
      apiGet("/models/history")
        .then((h) => setHistory(((h as { history?: HistoryEntry[] }).history ?? []).slice(-20)))
        .catch(() => setHistory([]));
      const models = (await apiGet("/models")) as ModelsResponse;
      setData(models);
    } catch (e) {
      modelErr = e instanceof Error ? e.message : "Model info unavailable";
      setData({ trained: false });
    }
    try {
      const trainRows = (await apiGet("/sessions/training")) as TrainSessionRow[];
      setSessions(trainRows);
      setFocusedId((prev) => prev ?? (trainRows[0]?.session_id ?? null));
      const sel: Record<string, boolean> = {};
      trainRows.forEach((s) => {
        sel[s.session_id] = true;
      });
      setTrainSelected((prev) => {
        const merged = { ...sel };
        trainRows.forEach((s) => {
          if (s.session_id in prev) merged[s.session_id] = prev[s.session_id];
        });
        return merged;
      });
    } catch (e) {
      setMessage({
        text: e instanceof Error ? e.message : "Could not load recordings",
        type: "err",
      });
      setSessions([]);
    }
    if (modelErr) {
      setMessage((prev) => prev ?? { text: modelErr!, type: "info" });
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!focusedId) {
      setFocused(null);
      return;
    }
    apiGet(`/sessions/${encodeURIComponent(focusedId)}`)
      .then((row) => setFocused(row as TrainSessionRow))
      .catch(() => setFocused(sessions.find((s) => s.session_id === focusedId) ?? null));
  }, [focusedId, sessions]);

  const checkedTrainIds = useMemo(
    () => sessions.filter((s) => trainSelected[s.session_id]).map((s) => s.session_id),
    [sessions, trainSelected]
  );

  const trainIdsForHeader = useMemo(
    () => (checkedTrainIds.length ? checkedTrainIds : focusedId ? [focusedId] : []),
    [checkedTrainIds, focusedId]
  );

  async function handleTrain(ids: string[]) {
    if (!ids.length) {
      setMessage({ text: "Choose a recording from the list first.", type: "err" });
      return;
    }
    setTraining(true);
    setMessage(null);
    try {
      const extra: Record<string, string> = {};
      if (focusedId && fallbackLabel) extra[focusedId] = fallbackLabel;
      const labels = buildLabelPayload(ids, trainLabels, extra);
      const res = await trainInBackground({ session_ids: ids, labels, allow_synthetic: false }, setProgress);
      await load();
      setMessage({ text: `${describeResult(res)} — trained on ${ids.length} recording(s).`, type: "ok" });
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : "Training failed", type: "err" });
    } finally {
      setTraining(false);
      setProgress(null);
    }
  }

  async function handleDelete() {
    if (!focusedId) return;
    if (!window.confirm(`Delete recording ${focusedId}? This cannot be undone.`)) return;
    try {
      await apiDelete(`/sessions/${encodeURIComponent(focusedId)}`);
      setMessage({ text: "Recording deleted.", type: "ok" });
      setFocusedId(null);
      setFocused(null);
      await load();
    } catch (e) {
      setMessage({ text: e instanceof Error ? e.message : "Delete failed", type: "err" });
    }
  }

  const meta: ModelMetadata | undefined = data?.trained ? data.metadata : undefined;
  const metrics = meta?.validation_metrics;
  const classes = meta?.classes ?? [];

  return (
    <div className="page model-page">
      <header className="page-header">
        <div>
          <h1>Model &amp; recordings</h1>
          <p className="subtitle">Choose saved EEG files, review them, train, or play back on the dashboard</p>
        </div>
        <ModelHeaderActions
          loading={loading}
          training={training}
          hasFocus={Boolean(trainIdsForHeader.length)}
          onRefresh={load}
          onTrain={() => handleTrain(trainIdsForHeader)}
        />
      </header>

      {training && progress && (
        <div className="card train-progress" role="status">
          <div className="train-progress-text">
            {progress.message || "Training"}… {Math.round((progress.progress ?? 0) * 100)}%
          </div>
          <div className="experiment-progress">
            <span style={{ width: `${Math.round((progress.progress ?? 0) * 100)}%` }} />
          </div>
        </div>
      )}
      {message && (
        <div className={`banner banner-${message.type}`} role="status">
          {message.text}
          <button type="button" aria-label="Dismiss" onClick={() => setMessage(null)}>
            ×
          </button>
        </div>
      )}

      <DatasetChooser
        sessions={sessions}
        focusedId={focusedId}
        loading={loading}
        onChoose={setFocusedId}
        onRefresh={load}
      />

      <RecordLibrary
        sessions={sessions}
        focusedId={focusedId}
        loading={loading}
        onFocus={setFocusedId}
      />

      {sessions.length > 0 && (
        <div className="card model-train-table-card">
          <h3 className="card-title">Train on multiple recordings</h3>
          <p className="hint">Same controls as the Dataset page — check sessions to include in training.</p>
          <SessionTrainTable
            sessions={sessions as SessionTrainRow[]}
            selected={trainSelected}
            labels={trainLabels}
            training={training}
            showActions={false}
            onToggle={(id, on) => setTrainSelected((p) => ({ ...p, [id]: on }))}
            onSelectAll={(on) => {
              const next: Record<string, boolean> = {};
              sessions.forEach((s) => {
                next[s.session_id] = on;
              });
              setTrainSelected(next);
            }}
            onLabel={(id, lb) => setTrainLabels((p) => ({ ...p, [id]: lb }))}
            onTrain={() => handleTrain(checkedTrainIds.length ? checkedTrainIds : trainIdsForHeader)}
          />
        </div>
      )}

      {focused && (
        <SessionDetailCard
          session={focused}
          fallbackLabel={fallbackLabel}
          onFallback={setFallbackLabel}
          training={training}
          onTrain={() => handleTrain(focusedId ? [focusedId] : [])}
          onDelete={handleDelete}
          onExport={() => exportSessionToDownloads(focused.session_id, { participant_alias: focused.participant_alias, started_at: focused.started_at })}
          onPlay={() => navigate(`/?playback=${encodeURIComponent(focused.session_id)}`)}
          onCompare={() => navigate(`/compare?session=${encodeURIComponent(focused.session_id)}`)}
        />
      )}

      {!loading && !sessions.length && <ModelEmptySessions />}

      {!loading && data?.trained && meta && metrics && (
        <div className="model-layout">
          <div className="model-main">
            <TrainedModelHero meta={meta} metrics={metrics} classes={classes} />
            {metrics?.confusion_matrix && classes.length > 0 && (
              <div className="card">
                <h3 className="card-title">Confusion matrix</h3>
                <p className="hint">Rows = true state, columns = prediction, counted on held-out data.</p>
                <ConfusionMatrix matrix={metrics.confusion_matrix} labels={metrics.confusion_labels ?? classes} />
              </div>
            )}
            {meta.all_models && <ModelComparison allModels={meta.all_models} />}
            {history.length > 1 && <TrainingHistory history={history} />}
          </div>
          <aside className="model-aside">
            <div className="card">
              <h3 className="card-title">Pipeline config</h3>
              <dl className="kv-list">
                <dt>High-pass</dt>
                <dd>{meta.filter_config?.highpass_hz ?? "—"} Hz</dd>
                <dt>Low-pass</dt>
                <dd>{meta.filter_config?.lowpass_hz ?? "—"} Hz</dd>
                <dt>Mains notch</dt>
                <dd>{meta.filter_config?.mains_frequency ?? "—"} Hz</dd>
                <dt>Sample rate</dt>
                <dd>{meta.sampling_frequency} Hz</dd>
                <dt>Window</dt>
                <dd>{meta.window_duration} s</dd>
              </dl>
            </div>
            <h3 className="sr-only">Features</h3>
          </aside>
        </div>
      )}

      {!loading && !data?.trained && sessions.length > 0 && (
        <p className="hint center">No trained model yet — pick a recording above and use <strong>Train on this recording</strong>.</p>
      )}
    </div>
  );
}

function DatasetChooser({
  sessions,
  focusedId,
  loading,
  onChoose,
  onRefresh,
}: {
  sessions: TrainSessionRow[];
  focusedId: string | null;
  loading: boolean;
  onChoose: (id: string | null) => void;
  onRefresh: () => void;
}) {
  return (
    <div className="card model-dataset-card">
      <h3 className="card-title">Choose dataset</h3>
      <p className="hint">Pick a saved recording from <code>{PROJECT_RECORDINGS_PATH}</code> to review or train.</p>
      <div className="model-dataset-row">
        <label className="field model-dataset-select">
          <span>Recording</span>
          <select
            value={focusedId ?? ""}
            disabled={loading && !sessions.length}
            onChange={(e) => onChoose(e.target.value ? e.target.value : null)}
          >
            <option value="">{loading ? "Loading…" : "Select a dataset…"}</option>
            {sessions.map((s) => (
              <option key={s.session_id} value={s.session_id}>
                {s.participant_alias || "Anonymous"} · {formatSessionWhen(s.started_at)} · {s.sample_count ?? 0}{" "}
                samples · {s.session_id.slice(0, 8)}…
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="btn ghost" onClick={onRefresh} disabled={loading}>
          Refresh
        </button>
        <Link to="/dataset" className="btn ghost">
          All datasets
        </Link>
      </div>
    </div>
  );
}

function ModelHeaderActions({
  loading,
  training,
  hasFocus,
  onRefresh,
  onTrain,
}: {
  loading: boolean;
  training: boolean;
  hasFocus: boolean;
  onRefresh: () => void;
  onTrain: () => void;
}) {
  return (
    <div className="header-actions">
      <button type="button" className="btn ghost" onClick={onRefresh} disabled={loading || training}>
        Refresh
      </button>
      <button type="button" className="btn primary" onClick={onTrain} disabled={training || !hasFocus}>
        {training ? "Training…" : "Train on selected"}
      </button>
    </div>
  );
}

function RecordLibrary({
  sessions,
  focusedId,
  loading,
  onFocus,
}: {
  sessions: TrainSessionRow[];
  focusedId: string | null;
  loading: boolean;
  onFocus: (id: string) => void;
}) {
  return (
    <div className="card model-library-card">
      <h3 className="card-title">Recorded sessions</h3>
      <p className="hint">
        Files saved on stop recording under <code>{PROJECT_RECORDINGS_PATH}</code>. Click one to review.
      </p>
      {loading && !sessions.length ? (
        <p className="muted" aria-busy="true">
          Loading recordings… large files may take several seconds the first time.
        </p>
      ) : !sessions.length ? (
        <p className="muted">No recordings yet. Use <Link to="/">Dashboard</Link> → Start recording.</p>
      ) : (
        <ul className="session-pick-list">
          {sessions.map((s) => (
            <li key={s.session_id}>
              <button
                type="button"
                className={`session-pick-btn ${focusedId === s.session_id ? "active" : ""}`}
                onClick={() => onFocus(s.session_id)}
              >
                <span className="session-pick-title">{s.participant_alias || "Anonymous subject"}</span>
                <span className="session-pick-meta">
                  {formatSessionWhen(s.started_at)} · {formatDuration(s.duration_seconds, s.sample_count)} ·{" "}
                  {s.sample_count ?? 0} samples
                </span>
                <code className="session-pick-id">{s.session_id}</code>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function SessionDetailCard({
  session,
  fallbackLabel,
  onFallback,
  training,
  onTrain,
  onDelete,
  onExport,
  onPlay,
  onCompare,
}: {
  session: TrainSessionRow;
  fallbackLabel: string;
  onFallback: (v: string) => void;
  training: boolean;
  onTrain: () => void;
  onDelete: () => void;
  onExport: () => void;
  onPlay: () => void;
  onCompare: () => void;
}) {
  return (
    <div className="card model-detail-card">
      <h3 className="card-title">Recording details</h3>
      <dl className="session-detail-grid">
        <dt>Subject</dt>
        <dd>{session.participant_alias || "Anonymous"}</dd>
        <dt>Session ID</dt>
        <dd>
          <code>{session.session_id}</code>
        </dd>
        <dt>Started</dt>
        <dd>{formatSessionWhen(session.started_at)}</dd>
        <dt>Ended</dt>
        <dd>{formatSessionWhen(session.ended_at)}</dd>
        <dt>Duration</dt>
        <dd>{formatDuration(session.duration_seconds, session.sample_count, session.sampling_rate)}</dd>
        <dt>Samples</dt>
        <dd>{session.sample_count ?? 0}</dd>
        <dt>Protocol</dt>
        <dd>{session.experiment_protocol || "manual"}</dd>
        <dt>Row labels</dt>
        <dd>{formatLabelSummary(session.label_counts)}</dd>
        {session.notes ? (
          <>
            <dt>Notes</dt>
            <dd>{session.notes}</dd>
          </>
        ) : null}
      </dl>

      <label className="field">
        <span>Fallback label (if CSV rows have no label)</span>
        <select value={fallbackLabel} onChange={(e) => onFallback(e.target.value)}>
          {CLASS_LABELS.map((lb) => (
            <option key={lb || "csv"} value={lb}>
              {lb || "Use row labels only"}
            </option>
          ))}
        </select>
      </label>

      <div className="btn-row model-detail-actions">
        <button type="button" className="btn primary" disabled={training} onClick={onTrain}>
          {training ? "Training…" : "Train on this recording"}
        </button>
        <button type="button" className="btn secondary" onClick={onPlay}>
          Play on dashboard
        </button>
        <button type="button" className="btn secondary" onClick={onCompare}>
          Compare vs live
        </button>
        <button type="button" className="btn ghost" onClick={onExport}>
          Export copy to Downloads
        </button>
        <button type="button" className="btn danger ghost" onClick={onDelete}>
          Delete recording
        </button>
      </div>
    </div>
  );
}

function TrainedModelHero({
  meta,
  metrics,
  classes,
}: {
  meta: ModelMetadata;
  metrics: ModelMetadata["validation_metrics"];
  classes: string[];
}) {
  return (
    <div className="card model-hero">
      <div className="model-hero-top">
        <div>
          <span className="pill pill-ok">Trained</span>
          <h2>{modelLabel(meta.model_type)}</h2>
          <p className="hint">
            Last trained: {fmtDate(meta.training_date)}
            {meta.data_source && (
              <>
                {" "}
                · data: <strong>{meta.data_source}</strong>
              </>
            )}
            {meta.session_ids?.length ? <> · {meta.session_ids.length} session(s)</> : null}
          </p>
        </div>
        <div className="class-chips">
          {classes.map((c) => (
            <span key={c} className="class-chip">
              {c.replace(/_/g, " ")}
            </span>
          ))}
        </div>
      </div>
      <div className="metric-grid">
        <MetricTile
          label="Balanced accuracy"
          value={fmtPct(metrics?.balanced_accuracy_cv)}
          sub={
            meta.cv_strategy === "window_holdout"
              ? "Window-level CV — optimistic; record more trials"
              : `On held-out trials${deltaText(metrics?.balanced_accuracy_cv, meta.previous_balanced_accuracy_cv)}`
          }
        />
        <MetricTile label="F1 macro (CV)" value={fmtPct(metrics?.f1_macro_cv ?? metrics?.f1_macro_train)} />
        <MetricTile
          label="Training data"
          value={meta.n_windows !== undefined ? `${meta.n_windows} windows` : "—"}
          sub={meta.n_groups !== undefined ? `${meta.n_groups} trials/segments` : undefined}
        />
        <MetricTile
          label="Window"
          value={`${meta.window_duration}s`}
          sub={meta.training_seconds !== undefined ? `trained in ${meta.training_seconds}s` : `${meta.sampling_frequency} Hz`}
        />
      </div>
      {meta.class_counts && (
        <p className="hint">
          Windows per state:{" "}
          {Object.entries(meta.class_counts)
            .map(([k, n]) => `${k.replace(/_/g, " ")} ${n}`)
            .join(" · ")}
        </p>
      )}
      <p className="hint">
        Live guesses: <Link to="/">Dashboard</Link> → AI classifier panel.
      </p>
    </div>
  );
}

function deltaText(now?: number, prev?: number | null) {
  if (now === undefined || prev === undefined || prev === null) return "";
  const d = (now - prev) * 100;
  return ` · ${d >= 0 ? "+" : ""}${d.toFixed(1)} pts vs previous`;
}

function TrainingHistory({ history }: { history: HistoryEntry[] }) {
  return (
    <div className="card">
      <h3 className="card-title">Training history</h3>
      <p className="hint">
        Balanced accuracy on held-out trials after each run — more labeled trials should push it up. Grey = synthetic data.
      </p>
      <div className="history-bars">
        {history.map((h, i) => (
          <div
            key={`${h.training_date}-${i}`}
            className={`history-bar ${h.data_source === "synthetic" ? "synthetic" : ""}`}
            title={`${fmtDate(h.training_date)} · ${modelLabel(h.model_type)} · ${h.n_windows} windows · ${h.data_source}`}
          >
            <span style={{ height: `${Math.max(4, Math.round(h.balanced_accuracy_cv * 100))}%` }} />
            <em>{Math.round(h.balanced_accuracy_cv * 100)}</em>
          </div>
        ))}
      </div>
    </div>
  );
}

function ModelEmptySessions() {
  return (
    <div className="empty-state card">
      <h2>No recordings yet</h2>
      <ol>
        <li>
          <Link to="/">Dashboard</Link> → connect hardware or demo → <strong>Start recording</strong>.
        </li>
        <li>
          Tag states with label chips (blink, eyes open/closed, rest).
        </li>
        <li>
          <strong>Stop recording (save to project)</strong> — files land in <code>{PROJECT_RECORDINGS_PATH}</code> as CSV
          + JSON.
        </li>
        <li>Return here to train or play back.</li>
      </ol>
    </div>
  );
}