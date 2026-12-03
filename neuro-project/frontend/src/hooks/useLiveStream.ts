export { LiveStreamProvider, useLiveStream } from "./LiveStreamProvider";

import { API_BASE, apiUrl, fetchErrorMessage, fetchWithTimeout } from "./apiClient";

export function apiPost(path: string, body?: unknown, timeoutMs = 30000) {
  return apiSend("POST", path, body, timeoutMs);
}

export function apiPatch(path: string, body?: unknown) {
  return apiSend("PATCH", path, body);
}

export function apiPut(path: string, body?: unknown) {
  return apiSend("PUT", path, body);
}

async function apiSend(method: "POST" | "PATCH" | "PUT", path: string, body?: unknown, timeoutMs = 30000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(apiUrl(path.startsWith("/") ? path : `/${path}`), {
      method,
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    const text = await res.text();
    let json: Record<string, unknown> = {};
    if (text) {
      try {
        json = JSON.parse(text);
      } catch {
        if (!res.ok) {
          throw new Error(text.slice(0, 200) || res.statusText);
        }
      }
    }
    if (!res.ok) {
      const detail = json.detail as string | { msg?: string }[] | undefined;
      let message =
        typeof detail === "string"
          ? detail
          : Array.isArray(detail)
            ? detail.map((d) => d.msg ?? JSON.stringify(d)).join("; ")
            : res.statusText;
      if (res.status === 404 && (message === "Not Found" || !message)) {
        message = `API not found — restart backend: npm start (${API_BASE})`;
      }
      if (res.status >= 500 && message === "Internal Server Error") {
        message = (typeof json.detail === "string" && json.detail) || message;
      }
      throw new Error(message || "Request failed");
    }
    return json;
  } catch (e) {
    throw new Error(fetchErrorMessage(e));
  } finally {
    clearTimeout(timer);
  }
}

export async function apiGet(path: string, timeoutMs = 120_000) {
  try {
    const res = await fetchWithTimeout(
      apiUrl(path.startsWith("/") ? path : `/${path}`),
      {},
      timeoutMs
    );
    if (!res.ok) {
      const text = await res.text();
      let message = res.statusText;
      try {
        const json = JSON.parse(text) as { detail?: string };
        if (typeof json.detail === "string") message = json.detail;
      } catch {
        if (text) message = text.slice(0, 200);
      }
      throw new Error(message);
    }
    return res.json();
  } catch (e) {
    throw new Error(fetchErrorMessage(e));
  }
}

export async function apiDelete(path: string) {
  try {
    const res = await fetch(apiUrl(path.startsWith("/") ? path : `/${path}`), { method: "DELETE" });
    const text = await res.text();
    let json: Record<string, unknown> = {};
    if (text) {
      try {
        json = JSON.parse(text);
      } catch {
        if (!res.ok) throw new Error(text.slice(0, 200) || res.statusText);
      }
    }
    if (!res.ok) {
      const detail = json.detail as string | undefined;
      throw new Error(detail || res.statusText || "Delete failed");
    }
    return json;
  } catch (e) {
    throw new Error(fetchErrorMessage(e));
  }
}
