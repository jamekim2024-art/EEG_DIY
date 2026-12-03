let audioCtx: AudioContext | null = null;

function getCtx() {
  if (typeof window === "undefined") return null;
  if (!audioCtx) {
    try {
      audioCtx = new AudioContext();
    } catch {
      return null;
    }
  }
  if (audioCtx.state === "suspended") {
    void audioCtx.resume();
  }
  return audioCtx;
}

/** Short square-wave cue (headphones/speakers) when ESP32 buzzer is unavailable. */
export function playGameBeeps(beeps: number, gapMs = 90) {
  const ctx = getCtx();
  if (!ctx || beeps < 1) return;
  const n = Math.min(3, beeps);
  for (let i = 0; i < n; i++) {
    const start = ctx.currentTime + (i * gapMs) / 1000;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "square";
    osc.frequency.value = i === 0 && n === 1 ? 880 : i === 0 ? 740 : 620;
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(0.22, start + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.07);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(start);
    osc.stop(start + 0.08);
  }
}