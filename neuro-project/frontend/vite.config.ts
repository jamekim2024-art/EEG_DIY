import { defineConfig, createLogger, type LogLevel } from "vite";
import react from "@vitejs/plugin-react";

const logger = createLogger();
const BENIGN_WS = /ws proxy socket error|ECONNRESET|ECONNABORTED|EPIPE/i;

const customLogger = {
  ...logger,
  warn(msg: string, options?: { timestamp?: boolean }) {
    if (BENIGN_WS.test(msg)) return;
    logger.warn(msg, options);
  },
  error(msg: string, options?: { timestamp?: boolean }) {
    if (BENIGN_WS.test(msg)) return;
    logger.error(msg, options);
  },
  info(msg: string, options?: { timestamp?: boolean }) {
    logger.info(msg, options);
  },
  warnOnce(msg: string, options?: { timestamp?: boolean }) {
    if (BENIGN_WS.test(msg)) return;
    logger.warnOnce(msg, options);
  },
  clearScreen(type: LogLevel) {
    logger.clearScreen(type);
  },
  hasErrorLogged(error: Error) {
    return logger.hasErrorLogged(error);
  },
  hasWarned: logger.hasWarned,
};

export default defineConfig({
  customLogger,
  plugins: [react()],
  build: {
    // Served by FastAPI from frontend/dist in production (npm run start:prod).
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom", "react-router-dom"],
          charts: ["recharts"],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/ws": {
        target: "ws://127.0.0.1:8000",
        ws: true,
        changeOrigin: true,
        configure: (proxy) => {
          const swallow = (err: NodeJS.ErrnoException) => {
            const c = err?.code;
            if (c === "ECONNRESET" || c === "ECONNABORTED" || c === "EPIPE" || c === "ECONNREFUSED") return;
          };
          proxy.on("error", swallow);
          proxy.on("proxyReqWs", (_proxyReq, _req, socket) => {
            socket.on("error", swallow);
          });
        },
      },
    },
  },
});