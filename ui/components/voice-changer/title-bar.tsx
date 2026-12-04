"use client"

import { Activity, Minus, PanelBottomClose, Square, Upload, X } from "lucide-react"
import type { EngineStatus } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { cn } from "./controls"

export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      <circle cx="12" cy="12" r="8" strokeWidth="1.5" opacity=".55" />
      <path d="M1.5 12 H6 L7.2 9.6 L8.6 14.6 L10.2 6.2 L11.8 17.4 L13.4 7.8 L15 15 L16.4 10.4 L17.6 12 H22.5" strokeWidth="1.7" />
    </svg>
  )
}

export function TitleBar({
  status,
  connected,
  t,
  onImport,
}: {
  status: EngineStatus | null
  connected: boolean
  t: (k: TKey) => string
  onImport: () => void
}) {
  const api = typeof window !== "undefined" ? window.electronAPI : undefined
  const isMac = api?.platform === "darwin"
  const running = !!status?.running
  const loading = !!status?.rvc_loading
  const state = !connected ? t("loading") : loading ? t("loading") : running ? t("live") : t("idle")

  return (
    <header
      className="drag flex h-11 shrink-0 items-center gap-3 border-b border-line px-3"
      onDoubleClick={() => api?.maximize()}
    >
      <div className={cn("flex items-center gap-2.5", isMac ? "pl-[72px]" : "pl-1")}>
        <span className="grid h-7 w-7 place-items-center rounded-lg border border-line bg-panel-2">
          <BrandMark className="h-[18px] w-[18px] text-fg" />
        </span>
        <div className="leading-tight">
          <div className="text-[13px] font-semibold">RVC Voicechanger</div>
          <div className="font-mono text-[10px] text-dim">RVC · Realtime</div>
        </div>
      </div>

      <div className="mx-auto flex items-center gap-3 rounded-full border border-line px-3 py-1 font-mono text-[11px] tracking-[0.16em] text-muted">
        <span className="flex items-center gap-1.5 uppercase">
          <span
            className={cn("h-1.5 w-1.5 rounded-full", running ? "pulse-dot bg-ok" : loading ? "pulse-dot bg-warn" : "bg-dim")}
          />
          {state}
        </span>
        <span className="h-3 w-px bg-line-strong" />
        <span className="flex items-center gap-1 tabular-nums tracking-normal">
          <Activity className="h-3 w-3" />
          {Math.round(status?.latency_ms ?? 0)} ms
        </span>
      </div>

      <div className="no-drag flex items-center gap-2">
        {api ? (
          <button
            type="button"
            onClick={() => api.hideToTray()}
            className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[12px] text-muted hover:text-fg"
          >
            <PanelBottomClose className="h-3.5 w-3.5" />
            {t("tray")}
          </button>
        ) : null}
        <button
          type="button"
          onClick={onImport}
          className="flex h-8 items-center gap-1.5 rounded-lg bg-inv-bg px-3 text-[12px] font-medium text-inv-fg hover:opacity-90"
        >
          <Upload className="h-3.5 w-3.5" />
          {t("importModel").replace("RVC ", "")}
        </button>
        {api && !isMac ? (
          <div className="ml-1 flex items-center">
            <button type="button" aria-label="Minimize" onClick={() => api.minimize()} className="grid h-8 w-9 place-items-center rounded text-muted hover:bg-panel-2 hover:text-fg">
              <Minus className="h-4 w-4" />
            </button>
            <button type="button" aria-label="Maximize" onClick={() => api.maximize()} className="grid h-8 w-9 place-items-center rounded text-muted hover:bg-panel-2 hover:text-fg">
              <Square className="h-3.5 w-3.5" />
            </button>
            <button type="button" aria-label="Close" onClick={() => api.close()} className="grid h-8 w-9 place-items-center rounded text-muted hover:bg-danger hover:text-white">
              <X className="h-4 w-4" />
            </button>
          </div>
        ) : null}
      </div>
    </header>
  )
}
