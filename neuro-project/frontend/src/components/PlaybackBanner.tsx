import { useSearchParams } from "react-router-dom";
import { apiPost } from "../hooks/useLiveStream";
import type { SystemStatus } from "../types";

export function PlaybackBanner({
  status,
  onMessage,
}: {
  status: SystemStatus | null;
  onMessage: (text: string, type?: "ok" | "err" | "info") => void;
}) {
  const [, setSearch] = useSearchParams();
  if (!status?.playback_mode) return null;

  const sid = status.playback_session ?? "session";
  const name = (status as SystemStatus & { playback_participant?: string }).playback_participant ?? sid;

  return (
    <div className="playback-banner">
      <strong>Recorded playback</strong> — {name} <code>{sid}</code>
      <PlaybackBannerActions
        onPause={() => apiPost("/playback/pause").then(() => onMessage("Playback paused", "info"))}
        onResume={() => apiPost("/playback/resume").then(() => onMessage("Playback resumed", "ok"))}
        onLive={() => {
          apiPost("/disconnect")
            .then(() => {
              setSearch({});
              onMessage("Back to live — connect hardware or demo", "ok");
            })
            .catch((e) => onMessage(e instanceof Error ? e.message : "Failed", "err"));
        }}
      />
    </div>
  );
}

function PlaybackBannerActions({
  onPause,
  onResume,
  onLive,
}: {
  onPause: () => void;
  onResume: () => void;
  onLive: () => void;
}) {
  return (
    <div className="playback-actions">
      <button type="button" className="btn ghost" onClick={onPause}>
        Pause
      </button>
      <button type="button" className="btn ghost" onClick={onResume}>
        Resume
      </button>
      <button type="button" className="btn secondary" onClick={onLive}>
        Back to live
      </button>
    </div>
  );
}