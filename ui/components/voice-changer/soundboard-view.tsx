"use client"

import { useRef, useState } from "react"
import { Pause, Play, Trash2, UploadCloud } from "lucide-react"
import { assetUrl } from "@/lib/voice-changer/backend-api"
import type { SoundboardSound } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { Button, Card, Eyebrow, cn } from "./controls"

export function SoundboardView({
  sounds,
  t,
  onUpload,
  onDelete,
}: {
  sounds: SoundboardSound[]
  t: (k: TKey) => string
  onUpload: (file: File, name: string) => Promise<void>
  onDelete: (s: SoundboardSound) => void
}) {
  const [name, setName] = useState("")
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [playing, setPlaying] = useState<string | null>(null)
  const audio = useRef<HTMLAudioElement | null>(null)
  const input = useRef<HTMLInputElement>(null)

  async function play(s: SoundboardSound) {
    if (playing === s.id) {
      audio.current?.pause()
      setPlaying(null)
      return
    }
    audio.current?.pause()
    const url = await assetUrl(s.url)
    if (!url) return
    const el = new Audio(url)
    audio.current = el
    el.onended = () => setPlaying(null)
    el.onerror = () => setPlaying(null)
    setPlaying(s.id)
    el.play().catch(() => setPlaying(null))
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!file) return
    setBusy(true)
    try {
      await onUpload(file, name || file.name.replace(/\.[^.]+$/, ""))
      setName("")
      setFile(null)
      if (input.current) input.current.value = ""
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div>
        <div className="eyebrow">{t("soundboardEyebrow")}</div>
        <h1 className="mt-2 text-[28px] font-semibold tracking-tight">{t("soundboardTitle")}</h1>
        <p className="mt-1.5 text-[13px] text-muted">{t("soundboardSub")}</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <Card className="p-4">
          <form className="flex flex-col gap-4" onSubmit={submit}>
            <Eyebrow>{t("addSound")}</Eyebrow>
            <label className="flex flex-col gap-1.5 text-[12px] text-muted">
              {t("soundName")}
              <input
                id="sound-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={80}
                className="h-9 rounded-lg border border-line bg-panel-2 px-3 text-[13px] text-fg outline-none focus:border-line-strong"
              />
            </label>
            <div className="flex flex-col gap-1.5 text-[12px] text-muted">
              {t("audioFile")}
              <button
                type="button"
                onClick={() => input.current?.click()}
                className="flex min-h-[132px] flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-line-strong p-4 text-center hover:border-fg/50"
              >
                <UploadCloud className="h-5 w-5 text-fg/80" />
                <span className="text-[13px] text-fg">{file ? file.name : t("chooseFile")}</span>
                <span className="font-mono text-[10px] text-dim">{t("fileTypes")}</span>
              </button>
              <input
                ref={input}
                id="sound-file"
                type="file"
                accept=".mp3,.wav,.ogg,.m4a,.aac,.flac,.webm,audio/*"
                className="hidden"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </div>
            <Button type="submit" variant="primary" disabled={!file || busy}>
              {t("uploadSound")}
            </Button>
          </form>
        </Card>

        <Card className="p-4">
          <Eyebrow right={String(sounds.length)}>{t("sounds")}</Eyebrow>
          {sounds.length === 0 ? <p className="mt-4 text-[13px] text-muted">{t("noSounds")}</p> : null}
          <div className="mt-3 grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(200px,1fr))]">
            {sounds.map((s) => (
              <div key={s.id} className="group flex items-center gap-3 rounded-lg border border-line bg-panel-2 p-2.5">
                <button
                  type="button"
                  aria-label={`${playing === s.id ? "Pause" : "Play"} ${s.name}`}
                  onClick={() => play(s)}
                  className={cn(
                    "grid h-9 w-9 shrink-0 place-items-center rounded-lg border transition-colors",
                    playing === s.id ? "border-inv-bg bg-inv-bg text-inv-fg" : "border-line hover:border-line-strong",
                  )}
                >
                  {playing === s.id ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                </button>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-medium">{s.name}</div>
                  <div className="truncate font-mono text-[10px] text-dim">{s.filename}</div>
                </div>
                {!s.id.startsWith("default_") ? (
                  <button
                    type="button"
                    aria-label={`Delete ${s.name}`}
                    onClick={() => onDelete(s)}
                    className="grid h-7 w-7 place-items-center rounded text-dim opacity-0 hover:text-danger group-hover:opacity-100 focus:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  )
}
