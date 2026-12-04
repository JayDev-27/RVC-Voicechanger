/**
 * backend-api.ts — REST and WebSocket client for the local FastAPI backend.
 *
 * In the desktop app the UI is served by the backend itself, so its origin is
 * the backend. During `next dev` it falls back to the port Electron reports,
 * then to 8000.
 */
import type { Config, Devices, LibraryEntry, SoundboardSound, Voice } from "./types"

let backendPort: number | null = null

function servedByBackend(): boolean {
  if (typeof window === "undefined") return false
  const { protocol, hostname, port } = window.location
  return protocol === "http:" && (hostname === "127.0.0.1" || hostname === "localhost") && port !== "" && port !== "3000"
}

export async function getApiBase(): Promise<string> {
  if (!backendPort && servedByBackend()) backendPort = Number(window.location.port)
  if (!backendPort && typeof window !== "undefined" && window.electronAPI) {
    backendPort = await window.electronAPI.getBackendPort()
  }
  return `http://127.0.0.1:${backendPort ?? 8000}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const base = await getApiBase()
  const res = await fetch(`${base}${path}`, init)
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const message = (data && (data.error || data.detail)) || `Request failed (${res.status})`
    throw new Error(String(message))
  }
  return data as T
}

export const api = {
  voices: () => request<Voice[]>("/api/voices"),
  devices: () => request<Devices>("/api/devices"),
  config: () => request<Config>("/api/config"),
  saveConfig: (patch: Partial<Config>) =>
    request<{ ok: boolean }>("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),
  toggleFavorite: (id: string) => request<{ is_favorite: boolean }>(`/api/favorite/${encodeURIComponent(id)}`, { method: "POST" }),
  deleteModel: (id: string) => request<{ ok: boolean }>(`/api/model/${encodeURIComponent(id)}`, { method: "DELETE" }),
  uploadModel: (pth: File, index: File | null, name: string) => {
    const form = new FormData()
    form.append("pth_file", pth)
    if (index) form.append("index_file", index)
    form.append("model_name", name)
    return request<{ ok: boolean; voice?: Voice; error?: string }>("/api/upload-model", { method: "POST", body: form })
  },
  importModelPaths: (pthPath: string, indexPath: string | null, name: string) =>
    request<{ ok: boolean; voice?: Voice; error?: string }>("/api/import-model-paths", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pth_path: pthPath, index_path: indexPath, model_name: name }),
    }),
  library: () => request<LibraryEntry[]>("/api/library"),
  installVoice: (id: string) => request<{ ok: boolean; started: boolean }>(`/api/library/${encodeURIComponent(id)}/install`, { method: "POST" }),
  removeVoice: (id: string) => request<{ ok: boolean }>(`/api/library/${encodeURIComponent(id)}`, { method: "DELETE" }),
  uploadVoiceImage: (voiceId: string, file: File) => {
    const form = new FormData()
    form.append("file", file)
    return request<{ ok: boolean; image?: string; error?: string }>(`/api/voice/${encodeURIComponent(voiceId)}/image`, { method: "POST", body: form })
  },
  resetVoiceImage: (voiceId: string) => request<{ ok: boolean }>(`/api/voice/${encodeURIComponent(voiceId)}/image`, { method: "DELETE" }),
  downloadRmvpe: () => request<{ ok: boolean }>("/api/download-rmvpe", { method: "POST" }),
  soundboard: () => request<SoundboardSound[]>("/api/soundboard"),
  uploadSound: (file: File, name: string) => {
    const form = new FormData()
    form.append("file", file)
    form.append("name", name)
    return request<SoundboardSound[]>("/api/soundboard/upload", { method: "POST", body: form })
  },
  deleteSound: (id: string) => request<SoundboardSound[]>(`/api/soundboard/${encodeURIComponent(id)}`, { method: "DELETE" }),
}

export async function assetUrl(path: string | null | undefined): Promise<string | null> {
  if (!path) return null
  if (/^https?:\/\//.test(path)) return path
  return `${await getApiBase()}${path}`
}

export type WsMessage = { type: string; [key: string]: unknown }

/** WebSocket with exponential-backoff reconnect. */
export function connectBackend(onMessage: (msg: WsMessage) => void, onState: (open: boolean) => void) {
  let ws: WebSocket | null = null
  let stopped = false
  let delay = 1000
  let timer: ReturnType<typeof setTimeout> | null = null

  async function open() {
    const base = await getApiBase()
    if (stopped) return
    ws = new WebSocket(base.replace(/^http/, "ws") + "/ws")
    ws.onopen = () => {
      delay = 1000
      onState(true)
    }
    ws.onmessage = (event) => {
      try {
        onMessage(JSON.parse(event.data))
      } catch {
        /* ignore malformed frames */
      }
    }
    ws.onclose = () => {
      onState(false)
      if (stopped) return
      timer = setTimeout(open, delay)
      delay = Math.min(delay * 2, 15000)
    }
  }
  open()

  return {
    send(type: string, value?: unknown, extra?: Record<string, unknown>) {
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type, value, ...extra }))
    },
    close() {
      stopped = true
      if (timer) clearTimeout(timer)
      ws?.close()
    },
  }
}
