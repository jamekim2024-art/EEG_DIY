import { useLiveStream } from "../hooks/useLiveStream";

/** App-wide strip: backend unreachable, or reachable but the live socket is reconnecting. */
export function ConnectionBanner() {
  const { backendOnline, wsConnected, checkBackend, apiBase } = useLiveStream();

  if (backendOnline === false) {
    return (
      <div className="backend-offline-banner" role="alert">
        <strong>Backend offline</strong> — start the server, then retry:
        <code>{import.meta.env.DEV ? "cd neuro-project && npm start" : "cd neuro-project && npm run start:prod"}</code>
        <button type="button" className="btn secondary" onClick={() => checkBackend()}>
          Retry connection
        </button>
        <small className="hint">API: {apiBase}</small>
      </div>
    );
  }
  if (backendOnline && !wsConnected) {
    return (
      <div className="conn-strip" role="status">
        Live stream reconnecting…
      </div>
    );
  }
  return null;
}
