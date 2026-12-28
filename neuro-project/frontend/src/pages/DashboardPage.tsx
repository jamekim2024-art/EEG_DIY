import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { LivePayload, SystemStatus } from "../types";
import { apiPost, useLiveStream } from "../hooks/useLiveStream";
import { PlaybackBanner } from "../components/PlaybackBanner";
import { SignalWarnings } from "../components/SignalWarnings";
import { useDashboardPrefs } from "../hooks/useDashboardPrefs";
import { CollapsibleSection } from "../components/CollapsibleSection";
import { TestingGuide } from "../components/TestingGuide";
import { DashboardSidebar } from "../components/DashboardSidebar";
import { ToastStack, type ToastItem } from "../components/Toast";
import { AiPanel, ArtifactPanel, BandCards, StatusPanel } from "../components/Panels";
import { BuzzerPanel } from "../components/BuzzerPanel";
import { LiveBiosignalChart, SerialPlotterPanel, SpectrumChart } from "../components/Charts";
import { ExperimentResults } from "../components/ExperimentResults";

export function DashboardPage() {
  const { status, data, wsConnected, hasSignal, backendOnline } = useLiveStream();
  const { prefs, setPrefs, toggleSection, resetSections } = useDashboardPrefs();
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [autoStarted, setAutoStarted] = useState(false);
  const [testMode, setTestMode] = useState(false); // never remembered between visits
  const toastId = useRef(0);
  const simulation = Boolean(status?.simulation_mode && !status?.playback_mode);
  const [searchParams] = useSearchParams();
  const playbackQuery = searchParams.get("playback");
  const playbackBoot = useRef(false);
  const [playbackSnap, setPlaybackSnap] = useState<LivePayload | null>(null);
  const viewData: LivePayload =
    data.waveform?.filtered?.length || data.waveform?.raw?.length
      ? data
      : playbackSnap
        ? { ...data, ...playbackSnap, waveform: playbackSnap.waveform ?? data.waveform }
        : data;
  const hasTrace = hasSignal || Boolean(playbackSnap?.waveform?.filtered?.length || playbackSnap?.waveform?.raw?.length);

  const pushToast = useCallback((text: string, type: ToastItem["type"] = "info") => {
    const id = ++toastId.current;
    setToasts((prev) => [...prev.slice(-4), { id, text, type }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 4500);
  }, []);

  useEffect(() => {
    if (playbackQuery || status?.playback_mode) return;
    if (status?.esp32_connected && !status?.simulation_mode) {
      if (!autoStarted) setAutoStarted(true);
      return;
    }
    if (!prefs.autoConnect || autoStarted) return;
    if (status === null) return;
    setAutoStarted(true);
    if (!prefs.hardwareMode) return;
    apiPost("/connect/serial", { port: prefs.serialPort })
      .then((r) => {
        const used = (r as { port?: string }).port ?? prefs.serialPort;
        pushToast(`Connected to ${used} — real hardware`, "ok");
      })
      .catch((e) =>
        pushToast(
          e instanceof Error ? e.message : "Connect hardware manually (COM5, electrodes on subject)",
          "err"
        )
      );
  }, [
    playbackQuery,
    status,
    status?.playback_mode,
    status?.esp32_connected,
    status?.simulation_mode,
    prefs.autoConnect,
    prefs.hardwareMode,
    prefs.serialPort,
    autoStarted,
    pushToast,
  ]);

  useEffect(() => {
    if (!playbackQuery || playbackBoot.current) return;
    const skipLoad = status?.playback_mode && status.playback_session === playbackQuery;
    if (skipLoad) {
      playbackBoot.current = true;
      return;
    }
    playbackBoot.current = true;
    apiPost("/playback/load", { session_id: playbackQuery })
      .then((res) => {
        const snap = res as LivePayload;
        if (snap.waveform) setPlaybackSnap(snap);
        pushToast(`Playing session ${playbackQuery}`, "ok");
      })
      .catch((e) => {
        playbackBoot.current = false;
        pushToast(e instanceof Error ? e.message : "Playback failed", "err");
      });
  }, [playbackQuery, status?.playback_mode, status?.playback_session, pushToast]);

  return (
    <div className="dashboard">
      <ToastStack items={toasts} onDismiss={(id) => setToasts((p) => p.filter((t) => t.id !== id))} />

      <header className="dash-header">
        <div>
          <h1>Neuro Biosignal Dashboard</h1>
          <p className="subtitle">Live brain-wave visualization · educational prototype only</p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="btn ghost"
            onClick={() => setPrefs({ sidebarOpen: !prefs.sidebarOpen })}
            title="Toggle settings sidebar"
            aria-expanded={prefs.sidebarOpen}
          >
            {prefs.sidebarOpen ? "Hide settings" : "Show settings"}
          </button>
        </div>
      </header>

      <SignalWarnings status={status} testMode={testMode} />
      <PlaybackBanner status={status} onMessage={pushToast} />

      {!hasTrace && !status?.playback_mode && !playbackQuery && (
        <div className="welcome-banner">
          <strong>Live subject mode.</strong> Stick electrodes on the subject, pick <strong>COM5</strong>, click{" "}
          <strong>Connect hardware</strong>. No simulation unless you choose demo below.
        </div>
      )}

      <div className={`dash-layout ${prefs.sidebarOpen ? "" : "sidebar-hidden"}`}>
        <DashboardSidebar
          prefs={prefs}
          status={status}
          wsConnected={wsConnected}
          backendOnline={backendOnline}
          onPrefsChange={setPrefs}
          onToggleSection={toggleSection}
          onResetSections={resetSections}
          onMessage={pushToast}
          testMode={testMode}
          onTestModeChange={setTestMode}
        />

        <section className="dash-main" aria-label="Live data">
          <TestingGuide />

          {prefs.sections.status && (
            <CollapsibleSection title="System status" subtitle="Hardware, sampling, and signal quality" defaultOpen>
              <BuzzerPanel status={status} simulation={simulation} />
              <StatusPanel status={status as Record<string, unknown>} simulation={simulation} signalQuality={viewData.signalQuality} />
            </CollapsibleSection>
          )}

          {prefs.sections.waveform && (
            <CollapsibleSection
              title="Live brain-wave trace"
              subtitle={`${prefs.waveMode} signal · fixed −12 s → now · hover to read values`}
              defaultOpen
            >
              <LiveBiosignalChart data={viewData} mode={prefs.waveMode} height={prefs.chartHeight} onTryDemo={() => apiPost("/connect/demo", { mode: prefs.demoMode }).then(() => pushToast("Demo mode on", "ok"))} />
            </CollapsibleSection>
          )}

          {prefs.sections.plotter && (
            <CollapsibleSection title="Serial plotter view" subtitle="Same style as Arduino IDE plotter" defaultOpen={false}>
              <SerialPlotterPanel data={viewData} height={Math.max(160, prefs.chartHeight - 80)} />
            </CollapsibleSection>
          )}

          {prefs.sections.bands && (
            <CollapsibleSection title="Frequency bands" subtitle="Delta, theta, alpha, beta, gamma — toggle which bands to measure">
              <BandCards data={viewData} />
            </CollapsibleSection>
          )}

          {prefs.sections.spectrum && (
            <CollapsibleSection title="Power spectrum" subtitle="Welch PSD 1–45 Hz" defaultOpen={false}>
              <SpectrumChart data={viewData} height={Math.max(180, prefs.chartHeight - 60)} />
            </CollapsibleSection>
          )}

          {prefs.sections.ai && (
            <CollapsibleSection title="AI classifier" subtitle="Experimental state guess" defaultOpen={false}>
              <AiPanel data={viewData} />
            </CollapsibleSection>
          )}

          {prefs.sections.artifacts && (
            <CollapsibleSection title="Artifacts" subtitle="Lead-off, blinks, clipping" defaultOpen={false}>
              <ArtifactPanel data={viewData} />
            </CollapsibleSection>
          )}

          {prefs.sections.experiment && (
            <CollapsibleSection
              title="Test experiment"
              subtitle="Guided trials with live classifier and artifact checks"
              defaultOpen
            >
              <ExperimentPanel status={status} data={viewData} onMessage={pushToast} />
            </CollapsibleSection>
          )}
        </section>
      </div>

      <footer className="dash-footer">
        Not a medical device. For learning and research exploration only.
      </footer>
    </div>
  );
}

const PROTOCOL_NAMES: Record<string, string> = {
  eyes_open_vs_closed: "Eyes open / closed",
  blink_response: "Blink",
  all_states: "All states (open, closed, blink, rest)",
};

const PHASE_LABEL: Record<string, string> = {
  baseline: "Baseline",
  stimulus: "Task",
  recovery: "Recovery",
};

const TRIAL_CAP = 20;

function experimentTrialRows(exp: NonNullable<SystemStatus["experiment"]>) {
  if (exp.trials?.length) {
    return exp.trials;
  }
  const n = exp.total_trials_planned ?? exp.trial_cap ?? TRIAL_CAP;
  return Array.from({ length: n }, (_, i) => ({
    trial_number: i + 1,
    condition: "",
  }));
}

function ExperimentPanel({
  status,
  data,
  onMessage,
}: {
  status: SystemStatus | null;
  data: LivePayload;
  onMessage: (text: string, type?: ToastItem["type"]) => void;
}) {
  const exp = status?.experiment;
  const capStopSent = useRef(false);

  useEffect(() => {
    if (!exp?.active) {
      capStopSent.current = false;
      return;
    }
    const cap = exp.trial_cap ?? TRIAL_CAP;
    const completed = exp.trials_completed ?? 0;
    if (exp.active && completed >= cap && !capStopSent.current) {
      capStopSent.current = true;
      apiPost("/experiment/stop")
        .then(() => onMessage(`${cap} trials complete — experiment stopped.`, "ok"))
        .catch(() => onMessage("Could not stop experiment at trial cap", "err"));
      return;
    }
    if (!exp.active && completed >= cap && exp.protocol && !capStopSent.current) {
      capStopSent.current = true;
      onMessage(`${cap} trials complete — experiment finished.`, "ok");
    }
  }, [exp?.active, exp?.trials_completed, exp?.protocol, exp?.trial_cap, onMessage]);

  return (
    <>
      <ExperimentLive status={status} data={data} />
      <ExperimentResults active={Boolean(exp?.active)} trialsCompleted={exp?.trials_completed ?? 0} />
    </>
  );
}

const ARTIFACT_TEXT: Record<string, string> = {
  none: "Clean",
  lead_off: "Lead off",
  clipping: "Clipping",
  movement: "Movement",
  blink_candidate: "Blink",
  unknown: "Unknown",
};

function ExperimentLive({ status, data }: { status: SystemStatus | null; data: LivePayload }) {
  const exp = status?.experiment;
  const cur = exp?.current ?? null;
  const art = data.artifact;
  const artLabel =
    art?.type === "blink_candidate"
      ? `Blink${(art.blink_count ?? 0) > 1 ? ` ×${art.blink_count}` : ""}`
      : ARTIFACT_TEXT[art?.type ?? ""] ?? (art?.detected ? art?.type : "—");
  const pred = data.prediction ? data.prediction.replace(/_/g, " ") : "—";
  const conf = Math.round((data.confidence ?? 0) * 100);
  const expected = status?.recording_label?.replace(/_/g, " ") || "—";
  const agree =
    data.prediction &&
    status?.recording_label &&
    data.prediction === status.recording_label;

  if (!exp?.active) {
    const done = exp?.protocol && (exp.trials_completed ?? 0) > 0;
    return (
      <div className="experiment-panel">
        <div className="experiment-live-grid">
          <Readout label="Classifier" value={pred} detail={data.prediction ? `${conf}%` : "Train a model after a full run"} />
          <Readout label="Artifact" value={artLabel || "—"} warn={Boolean(art?.detected && art.type !== "blink_candidate")} />
          <Readout label="Quality" value={data.signalQuality != null ? String(Math.round(data.signalQuality)) : "—"} />
        </div>
        {done ? (
          <p className="muted">
            Last run: {PROTOCOL_NAMES[exp.protocol ?? ""] ?? exp.protocol} — {exp.trials_completed} trials saved with
            labels. Classifier agreement ignores “no model” and “uncertain” windows.
          </p>
        ) : (
          <p className="muted">No experiment running. Start one from the sidebar under Recording &amp; labels.</p>
        )}
      </div>
    );
  }

  const phaseLen = cur?.phase_seconds && cur.phase_seconds > 0 ? cur.phase_seconds : 1;
  const phaseFrac = cur ? Math.min(1, Math.max(0, 1 - cur.remaining_seconds / phaseLen)) : 0;
  const pct = cur
    ? Math.round(((cur.trial_number - 1 + phaseFrac) / Math.max(1, cur.total_trials)) * 100)
    : 0;
  const trialRows = experimentTrialRows(exp);
  const currentTrial = cur?.trial_number ?? 0;
  const completedCount = exp.trials_completed ?? 0;

  return (
    <div className={`experiment-panel phase-${cur?.phase ?? "idle"}`} aria-live="polite">
      <div className="experiment-trial-hero">
        <span className="muted">Trial</span>
        <strong className="experiment-trial-now">{currentTrial > 0 ? currentTrial : "—"}</strong>
        <span className="muted">of {exp.total_trials_planned ?? cur?.total_trials ?? TRIAL_CAP}</span>
      </div>
      <div className="experiment-phase">{cur ? PHASE_LABEL[cur.phase] ?? cur.phase : "Starting…"}</div>
      <div className="experiment-instruction">{cur ? cur.instruction : "Follow the protocol…"}</div>
      <div className="experiment-countdown">{cur ? `${Math.ceil(cur.remaining_seconds)}s` : ""}</div>
      <div
        className="experiment-progress"
        role="progressbar"
        aria-label="Experiment progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
      >
        <span style={{ width: `${pct}%` }} />
      </div>
      <div className="experiment-live-grid">
        <Readout label="Cue" value={expected} />
        <Readout label="Classifier" value={pred} detail={`${conf}%`} ok={Boolean(agree)} />
        <Readout
          label="Artifact"
          value={artLabel || "—"}
          warn={Boolean(art?.detected && art.type !== "none" && art.type !== "blink_candidate")}
        />
      </div>
      {trialRows.length > 0 && (
        <ul className="experiment-trial-counter-list live" aria-label="Trial counter">
          {trialRows.map((t) => {
            const done = completedCount >= t.trial_number;
            const active = currentTrial === t.trial_number;
            return (
              <li key={t.trial_number} className={`${active ? "active" : ""} ${done ? "done" : ""}`.trim()}>
                <span className="trial-num">{t.trial_number}</span>
                <span className="trial-cond">
                  {t.condition ? t.condition.replace(/_/g, " ") : active && cur ? cur.condition.replace(/_/g, " ") : "—"}
                </span>
                {active ? <span className="trial-now-tag">now</span> : null}
              </li>
            );
          })}
        </ul>
      )}
      <div className="experiment-meta">
        <span>{PROTOCOL_NAMES[exp.protocol ?? ""] ?? exp.protocol}</span>
        <span>
          Trial {cur ? `${cur.trial_number} / ${Math.min(cur.total_trials, TRIAL_CAP)}` : "—"}
        </span>
        <span>Saved label: {status?.recording_label || "—"}</span>
      </div>
      <p className="hint">
        Runs stop at {exp.trial_cap ?? TRIAL_CAP} trials. Beeps: 1 = task · 2 = relax · 3 = finished.
      </p>
    </div>
  );
}

function Readout({
  label,
  value,
  detail,
  warn,
  ok,
}: {
  label: string;
  value: string;
  detail?: string;
  warn?: boolean;
  ok?: boolean;
}) {
  return (
    <div className={`experiment-readout ${warn ? "warn" : ""} ${ok ? "ok" : ""}`}>
      <span className="experiment-readout-label">{label}</span>
      <strong>{value}</strong>
      {detail ? <span className="muted">{detail}</span> : null}
    </div>
  );
}
