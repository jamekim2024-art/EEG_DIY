import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { playGameBeeps } from "../lib/gameBeep";
import { apiPost, useLiveStream } from "../hooks/useLiveStream";

const W = 860;
const H = 240;
const GROUND = 198;
const DINO_X = 72;
const GRAVITY = 2200;
const JUMP_V = -620;

type Obstacle = { x: number; w: number; h: number };

export function DinoGamePage() {
  const { data, status, hasSignal } = useLiveStream();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [score, setScore] = useState(0);
  const [gameOver, setGameOver] = useState(false);
  const [running, setRunning] = useState(true);
  const stateRef = useRef({
    dinoY: GROUND - 44,
    vy: 0,
    ducking: false,
    obstacles: [] as Obstacle[],
    speed: 280,
    dist: 0,
    lastObstacleX: W + 200,
    lastBeepMs: 0,
    lastBlinkEdgeSeen: false,
    hitAnnounced: false,
  });
  const rafRef = useRef(0);
  const lastTRef = useRef(performance.now());

  const buzzerPulse = (beeps: number) => {
    playGameBeeps(beeps);
    void apiPost("/buzzer/pulse", { beeps }).catch(() => undefined);
  };

  const control = data.control;
  const blinkEdge = Boolean(control?.blink_edge);
  const eyesClosed = Boolean(control?.eyes_closed);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const s = stateRef.current;
      if (e.code === "Space" || e.key === " ") {
        e.preventDefault();
        if (!gameOver && s.dinoY >= GROUND - 44 - 1) {
          s.vy = JUMP_V;
          s.ducking = false;
        }
        if (gameOver) {
          restart();
        }
      }
      if (e.code === "ArrowDown") {
        s.ducking = true;
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === "ArrowDown") stateRef.current.ducking = false;
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [gameOver]);

  function restart() {
    const s = stateRef.current;
    s.dinoY = GROUND - 44;
    s.vy = 0;
    s.ducking = false;
    s.obstacles = [];
    s.speed = 280;
    s.dist = 0;
    s.lastObstacleX = W + 200;
    s.hitAnnounced = false;
    setGameOver(false);
    setRunning(true);
    setScore(0);
  }

  useEffect(() => {
    if (!running || gameOver) return;
    const s = stateRef.current;
    if (blinkEdge && !s.lastBlinkEdgeSeen && s.dinoY >= GROUND - 44 - 1) {
      s.vy = JUMP_V;
      s.ducking = false;
    }
    s.lastBlinkEdgeSeen = blinkEdge;
    if (eyesClosed) s.ducking = true;
    if (!blinkEdge) s.lastBlinkEdgeSeen = false;
  }, [blinkEdge, eyesClosed, running, gameOver]);

  useEffect(() => {
    if (!running) return;
    const canvas = canvasRef.current;
    if (!canvas) return;

    const loop = () => {
      const now = performance.now();
      const dt = Math.min(0.032, (now - lastTRef.current) / 1000);
      lastTRef.current = now;
      const s = stateRef.current;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = W * dpr;
      canvas.height = H * dpr;
      canvas.style.width = `${W}px`;
      canvas.style.height = `${H}px`;
      const ctx = canvas.getContext("2d");
      if (!ctx) {
        rafRef.current = requestAnimationFrame(loop);
        return;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      if (!gameOver) {
        s.vy += GRAVITY * dt;
        s.dinoY += s.vy * dt;
        const standH = s.ducking ? 22 : 44;
        const floorY = GROUND - standH;
        if (s.dinoY > floorY) {
          s.dinoY = floorY;
          s.vy = 0;
        }
        if (eyesClosed) s.ducking = true;

        s.dist += s.speed * dt;
        s.speed = Math.min(520, 280 + s.dist * 0.02);
        if (s.lastObstacleX > 420 + Math.random() * 180) {
          s.obstacles.push({
            x: W + 20,
            w: 14 + Math.random() * 10,
            h: 28 + Math.random() * 24,
          });
          s.lastObstacleX = 0;
        } else {
          s.lastObstacleX += s.speed * dt;
        }
        for (const o of s.obstacles) o.x -= s.speed * dt;
        s.obstacles = s.obstacles.filter((o) => o.x > -40);

        const dinoW = 36;
        const dinoH = s.ducking ? 22 : 44;
        const dinoTop = s.dinoY;
        const dinoBot = s.dinoY + dinoH;

        let nextDist = s.obstacles.length ? Infinity : 9999;
        for (const o of s.obstacles) {
          const gap = o.x - (DINO_X + dinoW);
          if (gap >= 0 && gap < nextDist) nextDist = gap;
          const hitX = o.x < DINO_X + dinoW && o.x + o.w > DINO_X;
          const hitY = o.x + o.w > DINO_X && o.x < DINO_X + dinoW;
          if (hitX && hitY && dinoBot > GROUND - o.h) {
            if (!s.hitAnnounced) {
              s.hitAnnounced = true;
              buzzerPulse(2);
              setGameOver(true);
              setRunning(false);
            }
          }
        }

        if (Number.isFinite(nextDist) && nextDist < 800) {
          let interval = 820;
          if (nextDist < 300) interval = 480;
          if (nextDist < 180) interval = 280;
          if (nextDist < 100) interval = 140;
          if (now - s.lastBeepMs >= interval) {
            s.lastBeepMs = now;
            buzzerPulse(1);
          }
        }

        setScore(Math.floor(s.dist / 8));
      }

      ctx.fillStyle = "#f8fafc";
      ctx.fillRect(0, 0, W, H);
      ctx.strokeStyle = "#64748b";
      ctx.beginPath();
      ctx.moveTo(0, GROUND + 0.5);
      ctx.lineTo(W, GROUND + 0.5);
      ctx.stroke();

      const s2 = stateRef.current;
      const dh = s2.ducking ? 22 : 44;
      ctx.fillStyle = "#0f172a";
      ctx.fillRect(DINO_X, s2.dinoY, 36, dh);
      ctx.fillStyle = "#334155";
      ctx.fillRect(DINO_X + 26, s2.dinoY + 6, 8, 8);

      ctx.fillStyle = "#16a34a";
      for (const o of s2.obstacles) {
        ctx.fillRect(o.x, GROUND - o.h, o.w, o.h);
        ctx.fillRect(o.x + o.w * 0.3, GROUND - o.h - 12, o.w * 0.5, 12);
      }

      if (gameOver) {
        ctx.fillStyle = "rgba(15, 23, 42, 0.55)";
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = "#0f172a";
        ctx.font = "bold 22px system-ui";
        ctx.textAlign = "center";
        ctx.fillText("Crashed — Space to restart", W / 2, H / 2);
      }

      rafRef.current = requestAnimationFrame(loop);
    };

    rafRef.current = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(rafRef.current);
  }, [running, gameOver, eyesClosed]);

  return (
    <div className="page dino-page">
      <header className="page-header">
        <div>
          <h1>Dino run</h1>
          <p className="subtitle">
            <strong>Blink</strong> to jump · <strong>Close eyes</strong> to duck · buzzer warns as obstacles get closer
          </p>
        </div>
        <Link to="/" className="btn ghost">
          Dashboard
        </Link>
      </header>
      <div className="dino-hud">
        <span className="pill">Score {score}</span>
        <span className={hasSignal ? "pill pill-ok" : "pill"}>
          EEG: {hasSignal ? (status?.esp32_connected ? "hardware" : "demo") : "no signal"}
        </span>
        <span className="pill">Blink: {control?.blink_active ? "yes" : "—"}</span>
        <span className="pill">Eyes closed: {eyesClosed ? "yes" : "—"}</span>
        <span className="muted">Keys: Space jump · ↓ duck</span>
        <button type="button" className="btn secondary" onClick={restart}>
          Restart
        </button>
      </div>
      <canvas ref={canvasRef} className="dino-canvas" width={W} height={H} aria-label="Dinosaur runner game" />
      <p className="hint">
        Obstacle buzzer: slow beeps when far, faster when close, double beep on hit. Connect ESP32 on the dashboard for
        hardware cues.
      </p>
    </div>
  );
}