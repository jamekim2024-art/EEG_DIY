import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { LivePayload, SystemStatus } from "../types";
import { apiPost, useLiveStream } from "../hooks/useLiveStream";
import { PlaybackBanner } from "../components/PlaybackBanner";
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
    if (!prefs.autoConnect || autoStarted) return;
    setAutoStarted(true);
    if (!prefs.hardwareMode) return;
    apiPost("/connect/serial", { port: prefs.serialPort })
      .then(() => pushToast(`Connected to ${prefs.serialPort} — real hardware`, "ok"))
      .catch((e) =>
        pushToast(
          e instanceof Error ? e.message : "Connect hardware manually (COM5, electrodes on subject)",
          "err"
        )
      );
  }, [playbackQuery, status?.playback_mode, prefs.autoConnect, prefs.hardwareMode, prefs.serialPort, autoStarted, pushToast]);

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
              subtitle={`${prefs.waveMode} signal · ~8 s rolling window`}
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
            <CollapsibleSection title="Experiment" subtitle="Guided trials: eyes open / closed, blink, rest" defaultOpen={false}>
              <ExperimentPanel status={status} />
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

function ExperimentPanel({ status }: { status: SystemStatus | null }) {
  const exp = status?.experiment;
  return (
    <>
      <ExperimentLive status={status} />
      <ExperimentResults active={Boolean(exp?.active)} trialsCompleted={exp?.trials_completed ?? 0} />
    </>
  );
}

function ExperimentLive({ status }: { status: SystemStatus | null }) {
  const exp = status?.experiment;
  const cur = exp?.current ?? null;

  if (!exp?.active) {
    const done = exp?.protocol && (exp.trials_completed ?? 0) > 0;
    return (
      <div className="experiment-panel">
        {done ? (
          <p className="muted">
            Last run: {PROTOCOL_NAMES[exp.protocol ?? ""] ?? exp.protocol} — {exp.trials_completed} trials completed and
            saved with labels.
          </p>
        ) : (
          <p className="muted">No experiment running. Start one from the sidebar under Recording &amp; labels.</p>
        )}
      </div>
    );
  }

  const pct = cur ? Math.round(((cur.trial_number - 1) / Math.max(1, cur.total_trials)) * 100) : 0;
  return (
    <div className={`experiment-panel phase-${cur?.phase ?? "idle"}`} aria-live="polite">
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
      <div className="experiment-meta">
        <span>{PROTOCOL_NAMES[exp.protocol ?? ""] ?? exp.protocol}</span>
        <span>Trial {cur ? `${cur.trial_number} / ${cur.total_trials}` : "—"}</span>
        <span>Label: {status?.recording_label || "—"}</span>
      </div>
      <p className="hint">Beeps: 1 = start the task · 2 = stop &amp; relax · 3 = experiment finished.</p>
    </div>
  );
}
