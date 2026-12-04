"use client"

import { useEffect, useState } from "react"
import { AudioLines, Cpu, Download, Layers, Mic, Plus, Settings2, SlidersHorizontal, Star, User, Volume2, Zap } from "lucide-react"
import type { Collection, EngineStatus, View } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { cn } from "./controls"

function NavItem({
  active,
  icon: Icon,
  label,
  onClick,
  badge,
}: {
  active?: boolean
  icon: typeof Mic
  label: string
  onClick: () => void
  badge?: string
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex h-9 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-[13px] transition-colors",
        active ? "bg-inv-bg font-medium text-inv-fg" : "text-fg/80 hover:bg-panel-2 hover:text-fg",
      )}
    >
      <Icon className="h-4 w-4 shrink-0" />
      <span className="truncate">{label}</span>
      {badge ? <span className="ml-auto font-mono text-[10px] tracking-[0.18em] opacity-70">{badge}</span> : null}
    </button>
  )
}

function AppVersion() {
  const [version, setVersion] = useState("1.3.0")
  useEffect(() => {
    const v = typeof window !== "undefined" ? window.electronAPI?.version : undefined
    if (v && v !== "0.0.0") setVersion(v)
  }, [])
  return <>v{version}</>
}

export function Sidebar({
  view,
  setView,
  collection,
  setCollection,
  categories,
  status,
  t,
  onImport,
}: {
  view: View
  setView: (v: View) => void
  collection: Collection
  setCollection: (c: Collection) => void
  categories: string[]
  status: EngineStatus | null
  t: (k: TKey) => string
  onImport: () => void
}) {
  const backend = status?.backend === "ai" ? "RVC AI" : status?.backend === "bypass" ? "Bypass" : "DSP"
  const pick = (c: Collection) => {
    setCollection(c)
    setView("voicebox")
  }
  const isCol = (kind: Collection["kind"], name?: string) =>
    view === "voicebox" && collection.kind === kind && (kind !== "category" || (collection as { name: string }).name === name)

  return (
    <aside className="flex w-[200px] shrink-0 flex-col gap-5 overflow-y-auto border-r border-line p-3">
      <div className="flex flex-col gap-1">
        <span className="eyebrow px-2.5 pb-1">{t("mode")}</span>
        <NavItem active={view === "voicebox"} icon={Mic} label={t("voicebox")} onClick={() => setView("voicebox")} badge={view === "voicebox" ? "ON" : undefined} />
        <NavItem active={view === "library"} icon={Download} label={t("voiceLibrary")} onClick={() => setView("library")} badge={view === "library" ? "ON" : undefined} />
        <NavItem active={view === "voicelab"} icon={SlidersHorizontal} label={t("voicelab")} onClick={() => setView("voicelab")} badge={view === "voicelab" ? "ON" : undefined} />
        <NavItem icon={Plus} label={t("importModel")} onClick={onImport} />
        <NavItem active={view === "soundboard"} icon={Volume2} label={t("soundboard")} onClick={() => setView("soundboard")} badge={view === "soundboard" ? "ON" : undefined} />
        <NavItem active={view === "settings"} icon={Settings2} label={t("settings")} onClick={() => setView("settings")} badge={view === "settings" ? "ON" : undefined} />
      </div>

      <div className="flex flex-col gap-1">
        <span className="eyebrow px-2.5 pb-1">{t("collections")}</span>
        <NavItem active={isCol("all")} icon={Layers} label={t("allVoices")} onClick={() => pick({ kind: "all" })} />
        <NavItem active={isCol("favorites")} icon={Star} label={t("favorites")} onClick={() => pick({ kind: "favorites" })} />
        <NavItem active={isCol("mine")} icon={User} label={t("myVoices")} onClick={() => pick({ kind: "mine" })} />
        {categories.map((name) => (
          <button
            key={name}
            type="button"
            onClick={() => pick({ kind: "category", name })}
            className={cn(
              "flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-left text-[12.5px] transition-colors",
              isCol("category", name) ? "bg-panel-2 text-fg" : "text-muted hover:text-fg",
            )}
          >
            <span className="h-1 w-1 rounded-full bg-current opacity-60" />
            <span className="truncate">{name}</span>
          </button>
        ))}
      </div>

      <div className="mt-auto flex flex-col gap-2 rounded-xl border border-line bg-panel p-3">
        <div className="flex items-center justify-between">
          <span className="eyebrow">{t("engine")}</span>
          <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-dim">
            <AppVersion />
          </span>
        </div>
        {[
          { icon: Cpu, label: t("backend"), value: backend },
          { icon: Zap, label: t("latency"), value: `${Math.round(status?.latency_ms ?? 0)} ms` },
          { icon: AudioLines, label: t("chunk"), value: `${status?.rvc_chunk_ms ?? 256} ms` },
        ].map((row) => (
          <div key={row.label} className="flex items-center justify-between text-[12px]">
            <span className="flex items-center gap-1.5 text-muted">
              <row.icon className="h-3.5 w-3.5" />
              {row.label}
            </span>
            <span className="font-mono tabular-nums">{row.value}</span>
          </div>
        ))}
        <div className="truncate border-t border-line pt-2 font-mono text-[11px] text-dim">
          {t("voice")}: <span className="text-fg">{status?.voice_name ?? "Original"}</span>
        </div>
      </div>
    </aside>
  )
}
