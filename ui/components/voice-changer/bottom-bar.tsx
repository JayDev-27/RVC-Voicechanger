"use client"

import { useEffect, useRef } from "react"
import { Headphones, Mic2, Power } from "lucide-react"
import type { Config, EngineStatus } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { Switch, cn } from "./controls"

function Waveform({ status }: { status: EngineStatus | null }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const wave = status?.waveform
  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const dpr = window.devicePixelRatio || 1
    const { width, height } = canvas.getBoundingClientRect()
    canvas.width = Math.max(1, width * dpr)
    canvas.height = Math.max(1, height * dpr)
    const ctx = canvas.getContext("2d")
    if (!ctx) return
    ctx.scale(dpr, dpr)
    const fg = getComputedStyle(document.documentElement).getPropertyValue("--fg").trim() || "#fff"
    const line = getComputedStyle(document.documentElement).getPropertyValue("--line-strong").trim() || "#333"
    ctx.clearRect(0, 0, width, height)
    ctx.strokeStyle = line
    ctx.setLineDash([2, 3])
    ctx.beginPath()
    ctx.moveTo(0, height / 2)
    ctx.lineTo(width, height / 2)
    ctx.stroke()
    ctx.setLineDash([])
    if (!wave || wave.length < 2 || !status?.running) return
    ctx.strokeStyle = fg
    ctx.lineWidth = 1.4
    ctx.beginPath()
    wave.forEach((v, i) => {
      const x = (i / (wave.length - 1)) * width
      const y = height / 2 - Math.max(-1, Math.min(1, v * 2.2)) * (height / 2 - 2)
      if (i === 0) ctx.moveTo(x, y)
      else ctx.lineTo(x, y)
    })
    ctx.stroke()
  }, [wave, status?.running])
  return <canvas ref={ref} className="h-9 w-full" aria-hidden="true" />
}

function Meter({ label, level }: { label: string; level: number }) {
  const lit = Math.round(level * 24)
  return (
    <div className="flex items-center gap-2 font-mono text-[10px] text-dim">
      <span className="w-6 tracking-[0.16em]">{label}</span>
      <div className="flex flex-1 gap-[2px]">
        {Array.from({ length: 24 }, (_, i) => (
          <span key={i} className={cn("h-2 flex-1 rounded-[1px]", i < lit ? (i > 20 ? "bg-danger" : "bg-fg") : "bg-track")} />
        ))}
      </div>
      <span className="w-6 text-right tabular-nums">{Math.round(level * 100)}</span>
    </div>
  )
}

export function BottomBar({
  status,
  config,
  t,
  setToggle,
  onToggleEngine,
}: {
  status: EngineStatus | null
  config: Config | null
  t: (k: TKey) => string
  setToggle: (key: "hear_myself" | "voice_changer_enabled", v: boolean) => void
  onToggleEngine: () => void
}) {
  const running = !!status?.running
  return (
    <footer className="flex h-[92px] shrink-0 gap-3 border-t border-line p-3">
      <div className="flex w-[200px] shrink-0 flex-col justify-center gap-2.5 rounded-xl border border-line bg-panel px-3">
        {[
          { key: "hear_myself" as const, icon: Headphones, label: t("hearMyself"), sub: t("hearMyselfSub") },
          { key: "voice_changer_enabled" as const, icon: Mic2, label: t("voiceChanger"), sub: t("voiceChangerSub") },
        ].map((row) => (
          <div key={row.key} className="flex items-center gap-2">
            <row.icon className="h-4 w-4 shrink-0 text-muted" />
            <div className="min-w-0 flex-1 leading-tight">
              <div className="truncate text-[12px]">{row.label}</div>
              <div className="truncate font-mono text-[9px] uppercase tracking-[0.16em] text-dim">{row.sub}</div>
            </div>
            <Switch id={`toggle-${row.key}`} label={row.label} checked={!!config?.[row.key]} onChange={(v) => setToggle(row.key, v)} />
          </div>
        ))}
      </div>

      <div className="flex min-w-0 flex-1 gap-4 rounded-xl border border-line bg-panel px-4 py-2.5">
        <div className="flex min-w-0 flex-1 flex-col justify-between">
          <div className="flex justify-between">
            <span className="eyebrow">{t("waveform")}</span>
            <span className="font-mono text-[10px] text-dim tabular-nums">
              {status?.drops ?? 0} {t("drops")}
            </span>
          </div>
          <Waveform status={status} />
        </div>
        <div className="flex w-[220px] shrink-0 flex-col justify-center gap-2">
          <Meter label="IN" level={status?.input_level ?? 0} />
          <Meter label="OUT" level={status?.output_level ?? 0} />
        </div>
      </div>

      <button
        type="button"
        onClick={onToggleEngine}
        aria-pressed={running}
        className={cn(
          "flex w-[200px] shrink-0 flex-col items-center justify-center gap-1 rounded-xl border transition-colors",
          running ? "border-inv-bg bg-inv-bg text-inv-fg" : "border-line bg-panel hover:border-line-strong",
        )}
      >
        <Power className="h-5 w-5" />
        <span className="font-mono text-[12px] font-semibold uppercase tracking-[0.22em]">{running ? t("stopEngine") : t("startEngine")}</span>
        <span className={cn("font-mono text-[9px] uppercase tracking-[0.16em]", running ? "opacity-60" : "text-dim")}>
          {running ? t("pressSpaceStop") : t("pressSpaceStart")}
        </span>
      </button>
    </footer>
  )
}
