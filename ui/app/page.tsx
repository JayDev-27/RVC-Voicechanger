"use client"

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { api, connectBackend, type WsMessage } from "@/lib/voice-changer/backend-api"
import { TRANSLATIONS, type TKey } from "@/lib/voice-changer/translations"
import type { Collection, Config, Devices, EngineStatus, Lang, LibraryEntry, LibraryJob, SoundboardSound, View, Voice } from "@/lib/voice-changer/types"
import { TitleBar } from "@/components/voice-changer/title-bar"
import { Sidebar } from "@/components/voice-changer/sidebar"
import { VoiceGrid } from "@/components/voice-changer/voice-grid"
import { Inspector } from "@/components/voice-changer/inspector"
import { BottomBar } from "@/components/voice-changer/bottom-bar"
import { VoiceLabView } from "@/components/voice-changer/voicelab-view"
import { SettingsView } from "@/components/voice-changer/settings-view"
import { SoundboardView } from "@/components/voice-changer/soundboard-view"
import { UploadDialog } from "@/components/voice-changer/upload-dialog"
import { LibraryView } from "@/components/voice-changer/library-view"

type Toast = { id: number; text: string; tone: "info" | "error" }

/** Config key → WebSocket message the backend handles live. */
const WS_FOR: Partial<Record<keyof Config, string>> = {
  index_rate: "set_index_rate",
  protect: "set_protect",
  noise_gate_db: "set_noise_gate",
  compressor_ratio: "set_compressor",
  input_volume: "set_input_volume",
  output_volume: "set_output_volume",
  monitor_mix: "set_monitor_mix",
  hear_myself: "set_hear_myself",
  voice_changer_enabled: "set_voice_changer",
  input_device: "set_input_device",
  output_device: "set_output_device",
  monitor_device: "set_monitor_device",
  sample_rate: "set_sample_rate",
  buffer_size: "set_buffer_size",
  rvc_chunk_ms: "set_rvc_chunk_ms",
  rvc_f0_method: "set_f0_method",
}

export default function Home() {
  const [voices, setVoices] = useState<Voice[]>([])
  const [config, setConfigState] = useState<Config | null>(null)
  const [status, setStatus] = useState<EngineStatus | null>(null)
  const [devices, setDevices] = useState<Devices | null>(null)
  const [sounds, setSounds] = useState<SoundboardSound[]>([])
  const [library, setLibrary] = useState<LibraryEntry[]>([])
  const [connected, setConnected] = useState(false)
  const [view, setView] = useState<View>("voicebox")
  const [collection, setCollection] = useState<Collection>({ kind: "all" })
  const [chip, setChip] = useState("__all")
  const [search, setSearch] = useState("")
  const [uploadOpen, setUploadOpen] = useState(false)
  const [toasts, setToasts] = useState<Toast[]>([])
  const ws = useRef<ReturnType<typeof connectBackend> | null>(null)
  const searchRef = useRef<HTMLInputElement>(null)
  const configRef = useRef<Config | null>(null)
  configRef.current = config

  const lang: Lang = (config?.language as Lang) || "en"
  const t = useCallback((k: TKey) => TRANSLATIONS[lang][k] ?? TRANSLATIONS.en[k], [lang])

  const toast = useCallback((text: string, tone: Toast["tone"] = "info") => {
    const id = Date.now() + Math.random()
    setToasts((ts) => [...ts.slice(-3), { id, text, tone }])
    setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== id)), 4200)
  }, [])

  const refreshVoices = useCallback(() => api.voices().then(setVoices).catch(() => {}), [])
  const refreshDevices = useCallback(() => api.devices().then(setDevices).catch(() => {}), [])
  const refreshLibrary = useCallback(() => api.library().then(setLibrary).catch(() => {}), [])

  // ── boot ──────────────────────────────────────────────────────────────────
  useEffect(() => {
    refreshVoices()
    refreshDevices()
    refreshLibrary()
    api.config().then(setConfigState).catch(() => {})
    api.soundboard().then(setSounds).catch(() => {})

    const conn = connectBackend((msg: WsMessage) => {
      switch (msg.type) {
        case "init":
          if (msg.config) setConfigState(msg.config as Config)
          if (msg.status) setStatus(msg.status as EngineStatus)
          break
        case "vu_update": {
          const { type: _type, ...rest } = msg
          setStatus(rest as unknown as EngineStatus)
          break
        }
        case "voice_selected":
          if (msg.status) setStatus(msg.status as EngineStatus)
          refreshVoices()
          break
        case "models_refreshed":
          refreshVoices()
          refreshLibrary()
          break
        case "library_progress": {
          const { id, type: _t, ...job } = msg as unknown as { id: string; type: string } & LibraryJob
          setLibrary((list) => list.map((e) => (e.id === id ? { ...e, job: job as LibraryJob, installed: job.state === "installed" || e.installed } : e)))
          if (job.state === "installed") refreshLibrary()
          if (job.state === "error") toast(`Download failed: ${job.error ?? ""}`, "error")
          break
        }
        case "error":
          toast(String(msg.message ?? "Something went wrong"), "error")
          break
        case "rmvpe_downloaded":
          toast(msg.ok ? "RMVPE ready" : `RMVPE download failed: ${msg.error ?? ""}`, msg.ok ? "info" : "error")
          break
      }
    }, setConnected)
    ws.current = conn
    return () => conn.close()
  }, [refreshVoices, refreshDevices, refreshLibrary, toast])

  useEffect(() => {
    document.documentElement.dataset.theme = config?.theme === "light" ? "light" : "dark"
    document.documentElement.lang = lang
  }, [config?.theme, lang])

  // ── actions ───────────────────────────────────────────────────────────────
  const send = (type: string, value?: unknown, extra?: Record<string, unknown>) => ws.current?.send(type, value, extra)

  const setConfig = useCallback(<K extends keyof Config>(key: K, value: Config[K]) => {
    const prev = configRef.current
    if (!prev) return
    setConfigState({ ...prev, [key]: value })
    if (key === "reverb_room" || key === "reverb_damping") {
      const room = key === "reverb_room" ? (value as number) : prev.reverb_room
      const damping = key === "reverb_damping" ? (value as number) : prev.reverb_damping
      send("set_reverb", room, { damping })
      return
    }
    if (key === "rvc_f0_method" && value === "rmvpe") {
      api.downloadRmvpe().catch(() => {})
    }
    const msg = WS_FOR[key]
    if (msg) send(msg, value)
    else api.saveConfig({ [key]: value } as Partial<Config>).catch(() => {})
  }, [])

  const setPitch = (v: number) => {
    send("set_pitch", v)
    setStatus((s) => (s ? { ...s, pitch_semitones: v } : s))
  }

  const selectVoice = useCallback((v: Voice) => {
    send("select_voice", v.id)
    setStatus((s) => (s ? { ...s, selected_voice: v.id, voice_name: v.name, rvc_loading: v.id !== "original" } : s))
  }, [])

  const toggleEngine = useCallback(() => {
    if (!connected) return
    send(status?.running ? "stop_changer" : "start_changer")
  }, [connected, status?.running])

  const toggleFavorite = async (v: Voice) => {
    try {
      await api.toggleFavorite(v.id)
      refreshVoices()
    } catch (e) {
      toast(String((e as Error).message), "error")
    }
  }

  const deleteVoice = async (v: Voice) => {
    if (!window.confirm(`${t("deleteVoice")}: ${v.name}?`)) return
    try {
      await api.deleteModel(v.id)
      toast(t("deleted"))
      refreshVoices()
    } catch (e) {
      toast(String((e as Error).message), "error")
    }
  }

  const importResult = (res: { ok: boolean; voice?: Voice; error?: string }) => {
    if (res.ok) {
      toast(`${t("imported")}: ${res.voice?.name ?? ""}`)
      refreshVoices()
      return true
    }
    toast(res.error ?? "Import failed", "error")
    return false
  }

  // ── derived ───────────────────────────────────────────────────────────────
  const categories = useMemo(() => Array.from(new Set(voices.map((v) => v.category))), [voices])
  const activeVoice = voices.find((v) => v.id === status?.selected_voice) ?? voices.find((v) => v.active) ?? voices[0] ?? null

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return voices.filter((v) => {
      if (collection.kind === "favorites" && !v.is_favorite) return false
      if (collection.kind === "mine" && v.source !== "custom") return false
      if (collection.kind === "category" && v.category !== collection.name) return false
      if (chip !== "__all" && v.category !== chip) return false
      if (!q) return true
      return [v.name, v.category, v.speaker, v.description].some((s) => s?.toLowerCase().includes(q))
    })
  }, [voices, collection, chip, search])

  const eyebrow =
    `${t("voiceboxEyebrow")} · ` +
    (collection.kind === "all" ? t("allVoices") : collection.kind === "favorites" ? t("favorites") : collection.kind === "mine" ? t("myVoices") : collection.name)

  // ── keyboard shortcuts ────────────────────────────────────────────────────
  const filteredRef = useRef(filtered)
  filteredRef.current = filtered
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      const typing = el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable)
      const mod = e.metaKey || e.ctrlKey
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setView("voicebox")
        setTimeout(() => searchRef.current?.focus(), 0)
        return
      }
      if (mod && e.key === ",") {
        e.preventDefault()
        setView("settings")
        return
      }
      if (typing || mod || uploadOpen) return
      if (e.code === "Space" && !(el instanceof HTMLButtonElement)) {
        e.preventDefault()
        toggleEngine()
      } else if (/^[1-9]$/.test(e.key)) {
        const v = filteredRef.current[Number(e.key) - 1]
        if (v) selectVoice(v)
      } else if (e.key.toLowerCase() === "m" && configRef.current) {
        setConfig("voice_changer_enabled", !configRef.current.voice_changer_enabled)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [toggleEngine, selectVoice, setConfig, uploadOpen])

  return (
    <div className="flex h-screen flex-col bg-bg text-fg">
      <TitleBar status={status} connected={connected} t={t} onImport={() => setUploadOpen(true)} />
      <div className="flex min-h-0 flex-1">
        <Sidebar
          view={view}
          setView={setView}
          collection={collection}
          setCollection={(c) => {
            setCollection(c)
            setChip("__all")
          }}
          categories={categories}
          status={status}
          t={t}
          onImport={() => setUploadOpen(true)}
        />
        <main className="min-w-0 flex-1 overflow-y-auto p-4">
          {!connected ? (
            <div className="mb-3 rounded-lg border border-line bg-panel-2 px-3 py-2 text-[12px] text-muted">{t("backendOffline")}</div>
          ) : null}
          {view === "voicebox" ? (
            <VoiceGrid
              voices={filtered}
              allCount={voices.length}
              status={status}
              search={search}
              setSearch={setSearch}
              searchRef={searchRef}
              categories={categories}
              chip={chip}
              setChip={setChip}
              eyebrow={eyebrow}
              t={t}
              onSelect={selectVoice}
              onFavorite={toggleFavorite}
              onDelete={deleteVoice}
              onImport={() => setUploadOpen(true)}
            />
          ) : view === "library" ? (
            <LibraryView
              entries={library}
              selectedVoice={status?.selected_voice}
              t={t}
              onInstall={(e) => {
                api.installVoice(e.id).catch((err) => toast(String(err.message), "error"))
                setLibrary((list) => list.map((x) => (x.id === e.id ? { ...x, job: { state: "queued", progress: 0 } } : x)))
              }}
              onRemove={async (e) => {
                if (!window.confirm(`${t("remove")}: ${e.name}?`)) return
                await api.removeVoice(e.id).catch((err) => toast(String(err.message), "error"))
                refreshLibrary()
                refreshVoices()
              }}
              onUse={(e) => {
                const v = voices.find((x) => x.id === e.voice_id)
                if (v) {
                  selectVoice(v)
                  setView("voicebox")
                }
              }}
            />
          ) : view === "voicelab" ? (
            <VoiceLabView
              voice={activeVoice}
              status={status}
              t={t}
              setMode={(m) => send("set_rvc_mode", m)}
              autoTune={() => activeVoice && setPitch(activeVoice.bridge_pitch ?? 0)}
              onImage={async (file) => {
                if (!activeVoice) return
                try {
                  const res = await api.uploadVoiceImage(activeVoice.id, file)
                  if (res.ok) toast(t("imageUpdated"))
                  refreshVoices()
                } catch (e) {
                  toast(String((e as Error).message), "error")
                }
              }}
              onResetImage={async () => {
                if (!activeVoice) return
                await api.resetVoiceImage(activeVoice.id).catch(() => {})
                refreshVoices()
              }}
            />
          ) : view === "settings" && config ? (
            <SettingsView config={config} status={status} devices={devices} lang={lang} t={t} set={setConfig} setPitch={setPitch} rescan={refreshDevices} />
          ) : view === "soundboard" ? (
            <SoundboardView
              sounds={sounds}
              t={t}
              onUpload={async (file, name) => {
                try {
                  setSounds(await api.uploadSound(file, name))
                } catch (e) {
                  toast(String((e as Error).message), "error")
                }
              }}
              onDelete={async (s) => {
                try {
                  setSounds(await api.deleteSound(s.id))
                } catch (e) {
                  toast(String((e as Error).message), "error")
                }
              }}
            />
          ) : null}
        </main>
        <Inspector voice={activeVoice} config={config} status={status} t={t} setPitch={setPitch} setConfig={(k, v) => setConfig(k, v as never)} />
      </div>
      <BottomBar status={status} config={config} t={t} setToggle={(k, v) => setConfig(k, v)} onToggleEngine={toggleEngine} />

      <UploadDialog
        open={uploadOpen}
        t={t}
        onClose={() => setUploadOpen(false)}
        onUploadFiles={async (pth, index, name) => {
          try {
            return importResult(await api.uploadModel(pth, index, name))
          } catch (e) {
            toast(String((e as Error).message), "error")
            return false
          }
        }}
        onImportPaths={async (pth, index, name) => {
          try {
            return importResult(await api.importModelPaths(pth, index, name))
          } catch (e) {
            toast(String((e as Error).message), "error")
            return false
          }
        }}
      />

      <div className="pointer-events-none fixed bottom-28 right-4 z-50 flex flex-col gap-2" aria-live="polite">
        {toasts.map((x) => (
          <div
            key={x.id}
            className={`pointer-events-auto max-w-[320px] rounded-lg border px-3 py-2 text-[12px] shadow-lg ${
              x.tone === "error" ? "border-danger/40 bg-panel text-danger" : "border-line bg-panel text-fg"
            }`}
          >
            {x.text}
          </div>
        ))}
      </div>
    </div>
  )
}
