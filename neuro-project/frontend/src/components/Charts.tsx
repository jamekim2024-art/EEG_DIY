import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
  Legend,
} from "recharts";
import type { LivePayload } from "../types";

type Props = { data: LivePayload; mode: "raw" | "filtered"; height?: number; onTryDemo?: () => void };

const MIN_CHART_SPAN_UV = 12;
const DEFAULT_WINDOW_S = 12;
const PAD_L = 56;
const PAD_R = 20;
const PAD_T = 14;
const PAD_B = 30;

type WavePoint = { t: number; v: number; lo: number; hi: number };

function buildWavePoints(data: LivePayload, mode: "raw" | "filtered"): WavePoint[] {
  const waveform = data.waveform;
  const series = mode === "raw" ? waveform?.raw : waveform?.filtered;
  const timeS = waveform?.time_s;
  const envLo = waveform?.envelope_min;
  const envHi = waveform?.envelope_max;
  if (!series?.length) return [];
  const fs = waveform?.sample_rate ?? 500;
  const n = series.length;
  const end = timeS?.[n - 1] ?? 0;
  return series.map((v, i) => {
    const t = timeS?.[i] ?? end - (n - 1 - i) / fs;
    const lo = envLo?.[i] ?? v;
    const hi = envHi?.[i] ?? v;
    return { t, v, lo: Math.min(lo, v), hi: Math.max(hi, v) };
  });
}

function computeYDomain(points: WavePoint[], sticky: MutableRefObject<[number, number] | null>) {
  if (points.length < 4) {
    sticky.current = null;
    return null;
  }
  let lo = Infinity;
  let hi = -Infinity;
  for (const p of points) {
    if (p.lo < lo) lo = p.lo;
    if (p.hi > hi) hi = p.hi;
  }
  const mid = (lo + hi) * 0.5;
  const span = Math.max(hi - lo, MIN_CHART_SPAN_UV);
  lo = mid - span * 0.5;
  hi = mid + span * 0.5;
  const pad = span * 0.14;
  const next: [number, number] = [lo - pad, hi + pad];
  const prev = sticky.current;
  if (!prev) {
    sticky.current = next;
    return next;
  }
  const prevSpan = prev[1] - prev[0];
  const expand = lo < prev[0] || hi > prev[1];
  const shrink = span < prevSpan * 0.5;
  if (expand || shrink) {
    sticky.current = next;
    return next;
  }
  return prev;
}

function formatY(v: number) {
  const a = Math.abs(v);
  if (a >= 100) return v.toFixed(0);
  if (a >= 10) return v.toFixed(1);
  if (a >= 1) return v.toFixed(2);
  return v.toFixed(3);
}

type HoverPick = { t: number; v: number } | null;

function drawLiveTrace(
  ctx: CanvasRenderingContext2D,
  cssW: number,
  cssH: number,
  dpr: number,
  points: WavePoint[],
  yDomain: [number, number],
  windowS: number,
  unit: string,
  modeLabel: string,
  hover: HoverPick
) {
  const plotW = Math.max(1, cssW - PAD_L - PAD_R);
  const plotH = Math.max(1, cssH - PAD_T - PAD_B);
  const tMin = -Math.max(windowS, 0.5);
  const tMax = 0;

  const xOf = (t: number) => PAD_L + ((t - tMin) / (tMax - tMin)) * plotW;
  const yOf = (v: number) => {
    const [yLo, yHi] = yDomain;
    return PAD_T + ((yHi - v) / (yHi - yLo || 1)) * plotH;
  };

  ctx.save();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  ctx.fillStyle = "#0b1220";
  ctx.fillRect(PAD_L, PAD_T, plotW, plotH);

  ctx.strokeStyle = "#1e293b";
  ctx.lineWidth = 1;
  const secLines = Math.ceil(windowS);
  for (let s = 0; s <= secLines; s++) {
    const t = -s;
    if (t < tMin - 0.01) break;
    const x = xOf(t);
    ctx.beginPath();
    ctx.moveTo(x, PAD_T);
    ctx.lineTo(x, PAD_T + plotH);
    ctx.stroke();
    ctx.fillStyle = "#64748b";
    ctx.font = "11px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(s === 0 ? "now" : `−${s}s`, x, cssH - 8);
  }

  for (let i = 0; i <= 5; i++) {
    const frac = i / 5;
    const v = yDomain[1] - frac * (yDomain[1] - yDomain[0]);
    const y = yOf(v);
    ctx.strokeStyle = "#1e293b";
    ctx.beginPath();
    ctx.moveTo(PAD_L, y);
    ctx.lineTo(PAD_L + plotW, y);
    ctx.stroke();
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px ui-monospace, monospace";
    ctx.textAlign = "right";
    ctx.fillText(`${formatY(v)}`, PAD_L - 6, y + 4);
  }

  if (yDomain[0] < 0 && yDomain[1] > 0) {
    ctx.strokeStyle = "#475569";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(PAD_L, yOf(0));
    ctx.lineTo(PAD_L + plotW, yOf(0));
    ctx.stroke();
    ctx.setLineDash([]);
  }

  ctx.save();
  ctx.beginPath();
  ctx.rect(PAD_L, PAD_T, plotW, plotH);
  ctx.clip();

  const inWin = points.filter((p) => p.t >= tMin - 0.02 && p.t <= tMax + 0.02);
  if (inWin.length < 2) {
    ctx.restore();
    ctx.fillStyle = "#94a3b8";
    ctx.font = "13px system-ui";
    ctx.textAlign = "center";
    ctx.fillText("Waiting for samples…", PAD_L + plotW / 2, PAD_T + plotH / 2);
    ctx.restore();
    return;
  }

  ctx.beginPath();
  let started = false;
  for (const p of inWin) {
    const x = xOf(p.t);
    const y = yOf(p.hi);
    if (!started) {
      ctx.moveTo(x, y);
      started = true;
    } else ctx.lineTo(x, y);
  }
  for (let i = inWin.length - 1; i >= 0; i--) {
    ctx.lineTo(xOf(inWin[i].t), yOf(inWin[i].lo));
  }
  ctx.closePath();
  ctx.fillStyle = "rgba(56, 189, 248, 0.12)";
  ctx.fill();

  ctx.beginPath();
  started = false;
  for (const p of inWin) {
    const x = xOf(p.t);
    const y = yOf(p.v);
    if (!started) {
      ctx.moveTo(x, y);
      started = true;
    } else ctx.lineTo(x, y);
  }
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 2;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.stroke();

  if (hover) {
    let hp = inWin[0];
    let bestD = Infinity;
    for (const p of inWin) {
      const d = Math.abs(p.t - hover.t);
      if (d < bestD) {
        bestD = d;
        hp = p;
      }
    }
    const hx = xOf(hp.t);
    const hy = yOf(hp.v);
    ctx.strokeStyle = "rgba(251, 191, 36, 0.7)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(hx, PAD_T);
    ctx.lineTo(hx, PAD_T + plotH);
    ctx.stroke();
    ctx.fillStyle = "#fbbf24";
    ctx.beginPath();
    ctx.arc(hx, hy, 5, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.restore();

  const xNow = xOf(0);
  ctx.strokeStyle = "rgba(251, 191, 36, 0.75)";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(xNow, PAD_T);
  ctx.lineTo(xNow, PAD_T + plotH);
  ctx.stroke();

  ctx.fillStyle = "#cbd5e1";
  ctx.font = "11px system-ui";
  ctx.textAlign = "left";
  ctx.fillText(`${modeLabel} · ${tMin}s … 0 (now) · ${unit}`, PAD_L, 12);
  ctx.restore();
}

function LiveBiosignalChartInner({ data, mode, height = 400, onTryDemo }: Props) {
  const waveform = data.waveform;
  const windowS = waveform?.window_seconds ?? DEFAULT_WINDOW_S;
  const points = useMemo(() => buildWavePoints(data, mode), [data, mode]);
  const ySticky = useRef<[number, number] | null>(null);
  const yDomain = useMemo(() => computeYDomain(points, ySticky), [points]);
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(640);
  const [hover, setHover] = useState<HoverPick>(null);
  const [hoverInfo, setHoverInfo] = useState<{ t: number; v: number } | null>(null);
  const dprRef = useRef(Math.min(typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1, 2));

  useEffect(() => {
    dprRef.current = Math.min(window.devicePixelRatio || 1, 2);
  }, []);

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w && w > 40) setWidth(w);
    });
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  const p2p = useMemo(() => {
    if (!points.length) return 0;
    let lo = Infinity;
    let hi = -Infinity;
    for (const p of points) {
      if (p.lo < lo) lo = p.lo;
      if (p.hi > hi) hi = p.hi;
    }
    return Number.isFinite(lo) ? hi - lo : 0;
  }, [points]);

  const pickHover = useCallback(
    (clientX: number) => {
      const canvas = canvasRef.current;
      if (!canvas || !points.length) return;
      const rect = canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      const plotW = Math.max(1, width - PAD_L - PAD_R);
      const tMin = -Math.max(windowS, 0.5);
      const frac = (x - PAD_L) / plotW;
      if (frac < 0 || frac > 1) {
        setHover(null);
        setHoverInfo(null);
        return;
      }
      const tPick = tMin + frac * (0 - tMin);
      let best = 0;
      let bestD = Infinity;
      for (let i = 0; i < points.length; i++) {
        const d = Math.abs(points[i].t - tPick);
        if (d < bestD) {
          bestD = d;
          best = i;
        }
      }
      const p = points[best];
      setHover({ t: p.t, v: p.v });
      setHoverInfo({ t: p.t, v: p.v });
    },
    [points, width, height, windowS, yDomain]
  );

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !points.length || !yDomain) return;
    const dpr = dprRef.current;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    drawLiveTrace(
      ctx,
      width,
      height,
      dpr,
      points,
      yDomain,
      windowS,
      waveform?.units ?? "µV",
      mode === "raw" ? "Raw AC" : "0.5–45 Hz filtered",
      hover
    );
  }, [points, yDomain, width, height, windowS, waveform?.units, mode, hover, data.waveform?.tick_us]);

  if (!points.length) {
    return (
      <div className="empty-chart live-trace-empty">
        <p>No live signal yet</p>
        <p className="muted">Connect your ESP32 in the sidebar, or try demo mode to preview the chart.</p>
        {onTryDemo && (
          <button type="button" className="btn primary" onClick={onTryDemo}>
            Try demo signal
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="chart-wrap hero-chart live-trace-wrap" ref={wrapRef}>
      <div className="chart-meta live-trace-meta">
        <span>{mode === "raw" ? "AC-coupled raw" : "Band-pass filtered"}</span>
        <span className="live-trace-pill">
          fixed window −{windowS.toFixed(0)} s → now
          {waveform?.coverage_seconds != null && waveform.coverage_seconds < windowS - 0.5
            ? ` · filling (${waveform.coverage_seconds.toFixed(1)} s)`
            : ""}
        </span>
        <span>
          {formatY(p2p)} {waveform?.units ?? "µV"} peak-to-peak
        </span>
        {hoverInfo && (
          <span className="live-trace-hover-readout">
            {hoverInfo.t >= -0.05 ? "now" : `${hoverInfo.t.toFixed(2)} s`} · {formatY(hoverInfo.v)}{" "}
            {waveform?.units ?? "µV"}
          </span>
        )}
        <span>~{Math.round(waveform?.sample_rate ?? 0)} Hz</span>
      </div>
      <canvas
        ref={canvasRef}
        className="live-trace-canvas"
        role="img"
        aria-label="Live brain wave trace"
        onMouseMove={(e) => pickHover(e.clientX)}
        onMouseLeave={() => {
          setHover(null);
          setHoverInfo(null);
        }}
      />
    </div>
  );
}

export const LiveBiosignalChart = memo(LiveBiosignalChartInner);

export function SerialPlotterPanel({ data, height = 200 }: { data: LivePayload; height?: number }) {
  const points = useMemo(() => {
    const raw = data.waveform?.raw ?? [];
    const filt = data.waveform?.filtered ?? [];
    const n = Math.min(raw.length, filt.length, 800);
    if (!n) return [];
    const off = Math.max(0, raw.length - n);
    const unit = data.waveform?.units ?? "µV";
    return Array.from({ length: n }, (_, i) => ({
      i,
      filteredUv: filt[off + i] ?? raw[off + i],
      rawUv: raw[off + i] ?? 0,
      unit,
    }));
  }, [data]);

  if (!points.length) return <p className="muted center">Waiting for stream…</p>;

  return (
    <div className="chart-wrap">
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={points} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
          <XAxis dataKey="i" hide />
          <YAxis stroke="#64748b" tick={{ fill: "#94a3b8", fontSize: 11 }} width={40} />
          <Tooltip contentStyle={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8 }} />
          <Legend wrapperStyle={{ color: "#94a3b8" }} />
          <Line name="Filtered" type="monotone" dataKey="filteredUv" stroke="#22c55e" dot={false} strokeWidth={1.5} isAnimationActive={false} />
          <Line name="Raw (AC)" type="monotone" dataKey="rawUv" stroke="#f59e0b" dot={false} strokeWidth={1} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function SpectrumChart({ data, height = 220 }: { data: LivePayload; height?: number }) {
  const freqs = data.psd?.freqs ?? [];
  const values = data.psd?.values ?? [];
  if (!freqs.length) return <p className="muted center">Spectrum will appear once data is streaming.</p>;
  const points = freqs.map((f, i) => ({ f: Number(f.toFixed(1)), p: values[i] }));

  return (
    <div className="chart-wrap">
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={points} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
          <XAxis dataKey="f" stroke="#64748b" tick={{ fill: "#94a3b8", fontSize: 11 }} label={{ value: "Hz", position: "insideBottomRight", fill: "#94a3b8" }} />
          <YAxis stroke="#64748b" tick={{ fill: "#94a3b8", fontSize: 11 }} width={40} />
          <Tooltip contentStyle={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8 }} />
          <Area type="monotone" dataKey="p" stroke="#a78bfa" fill="#7c3aed55" isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}