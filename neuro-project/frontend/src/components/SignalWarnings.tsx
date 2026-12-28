import type { SystemStatus } from "../types";

const SOURCE_NOTE: Record<string, string> = {
  test_wave: "The ESP32 is sending its built-in test wave.",
  demo: "The software demo signal is on.",
  playback: "An old recording is being played back.",
};

/** Large red warning while the signal is generated, plus recording and repetition alerts. */
export function SignalWarnings({ status, testMode }: { status: SystemStatus | null; testMode: boolean }) {
  const inTest = testMode || Boolean(status?.test_mode);
  const period = status?.repeat_period_samples;
  const alert = status?.recording_alert;
  return (
    <>
      {inTest && (
        <div className="test-mode-banner" role="alert">
          <strong>TEST MODE — NOT A REAL MEASUREMENT</strong>
          <p>
            {SOURCE_NOTE[status?.signal_source ?? ""] ?? "Recordings made now are saved as test data."} Do not use
            this data as study data.
          </p>
        </div>
      )}
      {alert && (
        <div className="signal-alert" role="alert">
          <strong>{alert}</strong> The samples saved before this were kept.
        </div>
      )}
      {period ? (
        <div className="signal-alert" role="alert">
          <strong>Repeating signal:</strong> it repeats every {period} samples. A real recording does not do this.
        </div>
      ) : null}
    </>
  );
}
