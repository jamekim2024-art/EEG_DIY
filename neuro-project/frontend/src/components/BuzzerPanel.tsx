import type { SystemStatus } from "../types";

type Props = {
  status: SystemStatus | null;
  simulation: boolean;
};

/** Mirrors ESP32 GPIO25 LED + GPIO26 buzzer (short lead-off beep). */
export function BuzzerPanel({ status, simulation }: Props) {
  const hardware = Boolean(status?.esp32_connected && !simulation);
  const leadOff = status?.lead_status === "disconnected" || status?.lead_status === "off";
  const buzzerOn = Boolean(status?.buzzer_active);
  const labelCue = status?.buzzer_reason === "label_cue";
  const leadBuzzer = status?.buzzer_reason === "lead" || (!status?.buzzer_reason && buzzerOn);
  const ledOn = Boolean(status?.led_active);

  if (simulation) {
    return (
      <div className="hardware-alerts card">
        <h3 className="card-title">Buzzer &amp; LED (hardware)</h3>
        <p className="muted">Demo mode — connect ESP32 to see live buzzer/LED state.</p>
        {labelCue && buzzerOn && (
          <p className="buzzer-sim-cue">🔊 Cue beep (simulated — would sound on GPIO26)</p>
        )}
        <p className="hint">
          On hardware: buzzer sounds when electrodes are off (lead-off) and as audio cues during trials. LED is on
          when leads are connected.
        </p>
      </div>
    );
  }

  if (!hardware) {
    return (
      <div className="hardware-alerts card">
        <h3 className="card-title">Buzzer &amp; LED (hardware)</h3>
        <p className="muted">Not connected — buzzer state appears after Connect hardware.</p>
      </div>
    );
  }

  return (
    <div className="hardware-alerts card">
      <h3 className="card-title">Buzzer &amp; LED (live from ESP32)</h3>
      <div className="alert-grid">
        <div className={`alert-tile buzzer-tile ${buzzerOn ? "active alarm" : "idle"}`}>
          <div className="alert-icon-wrap">
            <span className="alert-icon" aria-hidden>
              🔊
            </span>
            {buzzerOn && (
              <span className="sound-waves" aria-hidden>
                <i />
                <i />
                <i />
              </span>
            )}
          </div>
          <div className="alert-label">Buzzer</div>
          <div className="alert-state">{buzzerOn ? "SOUNDING" : "Silent"}</div>
          <p className="alert-detail">
            {labelCue
              ? status?.experiment?.active
                ? "Trial cue — 1 beep: start task · 2 beeps: stop & relax · 3 beeps: done."
                : "Label cue — eyes-closed segment ended, open your eyes."
              : buzzerOn && leadBuzzer
                ? "Lead-off detected — re-seat electrodes. Short beep on GPIO26."
                : "Leads OK — buzzer is off."}
          </p>
        </div>

        <div className={`alert-tile led-tile ${ledOn ? "active ok" : "idle warn"}`}>
          <div className="alert-icon-wrap">
            <span className={`led-dot ${ledOn ? "on" : "off"}`} aria-hidden />
          </div>
          <div className="alert-label">Status LED</div>
          <div className="alert-state">{ledOn ? "ON" : "OFF"}</div>
          <p className="alert-detail">
            {ledOn ? "Good contact — GPIO25 LED lit." : "Lead-off — LED off; brief buzzer pulse."}
          </p>
        </div>
      </div>

      {leadOff && (
        <div className="lead-off-banner">
          <strong>Lead off</strong> — AD8232 LO+ / LO− triggered. Attach electrodes; buzzer stops when contact returns.
        </div>
      )}

      <p className="hint rule-hint">
        Rule: <strong>Buzzer ON + LED OFF</strong> = electrodes disconnected.{" "}
        <strong>Buzzer OFF + LED ON</strong> = ready to record. Silent with good leads is normal.
      </p>
      <p className="hint">
        Wiring: GPIO26 → 470 Ω–1 kΩ → NPN base → collector to buzzer (−). Buzzer (+) to <strong>5 V</strong> if the
        module is 5 V rated (quieter on 3.3 V). An external{" "}
        <strong>10 kΩ</strong> from base to GND is optional — firmware holds GPIO26 low at boot if omitted.
      </p>
    </div>
  );
}
