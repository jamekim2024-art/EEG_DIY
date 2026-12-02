import { memo, useMemo, useRef } from "react";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
  ComposedChart,
  Legend,
  ReferenceLine,
} from "recharts";
import type { LivePayload } from "../types";

type Props = { data: LivePayload; mode: "raw" | "filtered"; height?: number; onTryDemo?: () => void };

/** Minimum vertical span so tiny EEG is visible; avoids a flat line when sticky scale locks near zero. */
const MIN_CHART_SPAN_UV = 12;

function LiveBiosignalChartInner({ data, mode, height = 300, onTryDemo }: Props) {
  const waveform = data.waveform;
  const ySticky = useRef<[number, number] | null>(null);
  const points = useMemo(() => {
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
      return { t, v, lo: Math.min(lo, v), hi: Math.max(hi, v), span: Math.max(hi, v) - Math.min(lo, v) };
    });
  }, [waveform, mode]);

  const yDomain = useMemo(() => {
    if (points.length < 4) {
      ySticky.current = null;
      return undefined;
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
    const pad = span * 0.12;
    const next: [number, number] = [lo - pad, hi + pad];
    const prev = ySticky.current;
    if (!prev) {
      ySticky.current = next;
      return next;
    }
    const prevSpan = prev[1] - prev[0];
    const expand = lo < prev[0] || hi > prev[1];
    const shrink = span < prevSpan * 0.55;
    if (expand || shrink) {
      ySticky.current = next;
      return next;
    }
    return prev;
  }, [points]);

  const unitLabel = waveform?.units ?? "µV";

  const formatY = (v: number) => {
    const a = Math.abs(v);
    if (a >= 100) return v.toFixed(0);
    if (a >= 10) return v.toFixed(1);
    if (a >= 1) return v.toFixed(2);
    return v.toFixed(3);
  };

  // Hooks must run every render — do not place useMemo below an early return.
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

  if (!points.length) {
    return (
      <div className="empty-chart">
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

  const tMin = points[0].t;
  const tMax = points[points.length - 1].t;

  return (
    <div className="chart-wrap hero-chart">
      <div className="chart-meta">
        <span>{mode === "raw" ? "AC-coupled raw" : "0.5–45 Hz"}</span>
        <span>0 = now</span>
        <span>
          {formatY(p2p)} {unitLabel} peak-to-peak
        </span>
        <span>~{Math.round(waveform?.sample_rate ?? 0)} Hz</span>
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <ComposedChart data={points} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
          <XAxis
            dataKey="t"
            type="number"
            domain={[tMin, tMax]}
            tickFormatter={(v) => `${Number(v).toFixed(1)}s`}
            stroke="#64748b"
            tick={{ fill: "#94a3b8", fontSize: 12 }}
          />
          <YAxis
            domain={yDomain ?? ["auto", "auto"]}
            stroke="#64748b"
            tick={{ fill: "#94a3b8", fontSize: 12 }}
            width={56}
            tickFormatter={(v) => formatY(Number(v))}
          />
          <Tooltip
            contentStyle={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8 }}
            formatter={(v: number, name: string) =>
              name === "span" ? [`${formatY(v)} ${unitLabel}`, "envelope"] : [`${formatY(v)} ${unitLabel}`, mode]
            }
            labelFormatter={(l) => `${Number(l).toFixed(2)} s`}
          />
          <ReferenceLine y={0} stroke="#475569" strokeDasharray="4 4" />
          <Area
            type="monotone"
            dataKey="lo"
            stackId="env"
            stroke="none"
            fill="transparent"
            isAnimationActive={false}
            legendType="none"
            tooltipType="none"
          />
          <Area
            type="monotone"
            dataKey="span"
            stackId="env"
            stroke="none"
            fill="#3b82f633"
            isAnimationActive={false}
            legendType="none"
            name="span"
          />
          <Line
            type="monotone"
            dataKey="v"
            stroke="#60a5fa"
            strokeWidth={1.75}
            dot={false}
            isAnimationActive={false}
            name={mode}
          />
        </ComposedChart>
      </ResponsiveContainer>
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
