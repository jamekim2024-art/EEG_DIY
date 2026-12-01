import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { LivePayload, SystemStatus } from "../types";
import { WS_URL, apiDisplayLabel, apiUrl, fetchWithTimeout } from "./apiClient";
import { dataStreamEqual, statusStreamEqual } from "./liveStreamCoalesce";

type LiveStreamValue = {
  status: SystemStatus | null;
  data: LivePayload;
  wsConnected: boolean;
  hasSignal: boolean;
  backendOnline: boolean | null;
  checkBackend: () => Promise<boolean>;
  apiBase: string;
};

const LiveStreamContext = createContext<LiveStreamValue | null>(null);

export function LiveStreamProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [data, setData] = useState<LivePayload>({});
  const [connected, setConnected] = useState(false);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const mountGen = useRef(0);
  const pendingStatus = useRef<SystemStatus | null | undefined>(undefined);
  const pendingData = useRef<LivePayload | undefined>(undefined);
  const rafId = useRef<number | null>(null);
  const flushTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const statusRef = useRef<SystemStatus | null>(null);
  const dataRef = useRef<LivePayload>({});

  const checkBackend = useCallback(async () => {
    try {
      const res = await fetchWithTimeout(apiUrl("/status"), {}, 5000);
      setBackendOnline(res.ok);
      return res.ok;
    } catch {
      setBackendOnline(false);
      return false;
    }
  }, []);

  useEffect(() => {
    checkBackend();
    const t = setInterval(checkBackend, 8000);
    return () => clearInterval(t);
  }, [checkBackend]);

  useEffect(() => {
    const gen = ++mountGen.current;

    const clearReconnect = () => {
      if (reconnectTimer.current) {
        clearTimeout(reconnectTimer.current);
        reconnectTimer.current = null;
      }
    };

    const closeSocket = () => {
      const ws = wsRef.current;
      wsRef.current = null;
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.onclose = null;
        ws.close(1000, "client disconnect");
      }
    };

    const connect = () => {
      if (gen !== mountGen.current) return;
      closeSocket();
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;
      ws.onopen = () => {
        if (gen === mountGen.current) setConnected(true);
      };
      ws.onclose = () => {
        setConnected(false);
        if (gen !== mountGen.current) return;
        clearReconnect();
        reconnectTimer.current = setTimeout(connect, 2500);
      };
      ws.onerror = () => {
        ws.close();
      };
      const flushPending = () => {
        if (rafId.current != null) cancelAnimationFrame(rafId.current);
        if (flushTimer.current != null) clearTimeout(flushTimer.current);
        rafId.current = null;
        flushTimer.current = null;
        if (gen !== mountGen.current) return;
        if (pendingStatus.current !== undefined) {
          const next = pendingStatus.current ?? null;
          if (!statusStreamEqual(statusRef.current, next)) {
            statusRef.current = next;
            setStatus(next);
          }
          pendingStatus.current = undefined;
        }
        if (pendingData.current !== undefined) {
          const next = pendingData.current;
          if (!dataStreamEqual(dataRef.current, next)) {
            dataRef.current = next;
            setData(next);
          }
          pendingData.current = undefined;
        }
      };

      // rAF batches renders to the display, but browsers pause it for hidden,
      // minimized or occluded windows — which froze bands/trace on stale values.
      // A timer fallback guarantees updates still land (~6 Hz worst case).
      const scheduleFlush = () => {
        if (rafId.current != null || flushTimer.current != null) return;
        rafId.current = requestAnimationFrame(flushPending);
        flushTimer.current = setTimeout(flushPending, 160);
      };

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.status) pendingStatus.current = msg.status as SystemStatus;
          if (msg.data) pendingData.current = msg.data as LivePayload;
          scheduleFlush();
        } catch {
          /* ignore */
        }
      };
    };

    connect();

    return () => {
      mountGen.current += 1;
      clearReconnect();
      if (rafId.current != null) cancelAnimationFrame(rafId.current);
      if (flushTimer.current != null) clearTimeout(flushTimer.current);
      rafId.current = null;
      flushTimer.current = null;
      closeSocket();
    };
  }, []);

  const hasSignal = Boolean(data.waveform?.raw?.length || data.waveform?.filtered?.length);

  const value = useMemo<LiveStreamValue>(
    () => ({
      status,
      data,
      wsConnected: connected,
      hasSignal,
      backendOnline,
      checkBackend,
      apiBase: apiDisplayLabel(),
    }),
    [status, data, connected, hasSignal, backendOnline, checkBackend]
  );

  return <LiveStreamContext.Provider value={value}>{children}</LiveStreamContext.Provider>;
}

export function useLiveStream(): LiveStreamValue {
  const ctx = useContext(LiveStreamContext);
  if (!ctx) {
    throw new Error("useLiveStream must be used within LiveStreamProvider");
  }
  return ctx;
}
