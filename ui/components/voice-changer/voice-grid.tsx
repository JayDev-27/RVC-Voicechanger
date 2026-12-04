"use client"

import { CheckCircle2, Loader2, Plus, Search, Star, Trash2 } from "lucide-react"
import type { RefObject } from "react"
import type { EngineStatus, Voice } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { Card, Stat, VoiceAvatar, cn } from "./controls"

const BADGE: Record<Voice["source"], string> = { system: "CLEAN", rvc: "RVC", custom: "CUSTOM" }

export function VoiceGrid({
  voices,
  allCount,
  status,
  search,
  setSearch,
  searchRef,
  categories,
  chip,
  setChip,
  eyebrow,
  t,
  onSelect,
  onFavorite,
  onDelete,
  onImport,
}: {
  voices: Voice[]
  allCount: number
  status: EngineStatus | null
  search: string
  setSearch: (s: string) => void
  searchRef: RefObject<HTMLInputElement | null>
  categories: string[]
  chip: string
  setChip: (c: string) => void
  eyebrow: string
  t: (k: TKey) => string
  onSelect: (v: Voice) => void
  onFavorite: (v: Voice) => void
  onDelete: (v: Voice) => void
  onImport: () => void
}) {
  const selected = status?.selected_voice
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card className="flex flex-wrap items-end justify-between gap-4 p-5">
        <div className="min-w-0">
          <div className="eyebrow">{eyebrow}</div>
          <h1 className="mt-2 text-[28px] font-semibold leading-tight tracking-tight">{t("headline")}</h1>
          <p className="mt-1.5 text-[13px] text-muted">{t("subhead")}</p>
        </div>
        <div className="flex gap-2">
          <Stat label={t("models")} value={allCount} />
          <Stat label={t("latency")} value={`${Math.round(status?.latency_ms ?? 0)} ms`} />
          <Stat label={t("infer")} value={`${Math.round(status?.rvc_infer_ms ?? 0)} ms`} />
        </div>
      </Card>

      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-[220px] flex-1">
          <span className="sr-only">{t("searchPlaceholder")}</span>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-dim" />
          <input
            ref={searchRef}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("searchPlaceholder")}
            className="h-9 w-full rounded-lg border border-line bg-panel pl-9 pr-3 text-[13px] outline-none placeholder:text-dim focus:border-line-strong"
          />
        </label>
        {["__all", ...categories].map((c) => (
          <button
            key={c}
            type="button"
            onClick={() => setChip(c)}
            className={cn(
              "h-8 rounded-full border px-3 text-[12px] transition-colors",
              chip === c ? "border-inv-bg bg-inv-bg text-inv-fg" : "border-line text-fg/80 hover:border-line-strong",
            )}
          >
            {c === "__all" ? t("all") : c}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-[repeat(auto-fill,minmax(176px,1fr))] gap-3">
        {voices.map((v, i) => {
          const isSel = v.id === selected
          const loading = isSel && !!status?.rvc_loading
          return (
            <div
              key={v.id}
              role="button"
              tabIndex={0}
              aria-pressed={isSel}
              onClick={() => onSelect(v)}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onSelect(v))}
              className={cn(
                "group relative flex cursor-pointer flex-col gap-3 rounded-xl border bg-panel p-3.5 text-left transition-colors",
                isSel ? "border-fg/60 shadow-[0_0_0_1px_var(--line-strong)]" : "border-line hover:border-line-strong",
              )}
            >
              {isSel ? (
                <span className="absolute -top-2.5 left-1/2 flex -translate-x-1/2 items-center gap-1 rounded-full bg-inv-bg px-2 py-0.5 font-mono text-[9px] font-semibold tracking-[0.16em] text-inv-fg">
                  {loading ? <Loader2 className="h-2.5 w-2.5 animate-spin" /> : <CheckCircle2 className="h-2.5 w-2.5" />}
                  {loading ? t("loading").toUpperCase() : t("loaded").toUpperCase()}
                </span>
              ) : null}
              <div className="flex items-center justify-between">
                <span className="rounded-full border border-line px-2 py-0.5 font-mono text-[9px] tracking-[0.16em] text-muted">{BADGE[v.source]}</span>
                <div className="flex items-center gap-1">
                  {v.source === "custom" ? (
                    <button
                      type="button"
                      aria-label={`${t("deleteVoice")}: ${v.name}`}
                      onClick={(e) => (e.stopPropagation(), onDelete(v))}
                      className="grid h-6 w-6 place-items-center rounded text-dim opacity-0 transition hover:text-danger group-hover:opacity-100 focus:opacity-100"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  ) : null}
                  <button
                    type="button"
                    aria-label={`${t("favorites")}: ${v.name}`}
                    aria-pressed={!!v.is_favorite}
                    onClick={(e) => (e.stopPropagation(), onFavorite(v))}
                    className={cn("grid h-6 w-6 place-items-center rounded", v.is_favorite ? "text-warn" : "text-dim hover:text-fg")}
                  >
                    <Star className="h-3.5 w-3.5" fill={v.is_favorite ? "currentColor" : "none"} />
                  </button>
                </div>
              </div>
              <div className="grid place-items-center py-1">
                <VoiceAvatar voice={v} size={64} />
              </div>
              <div className="min-w-0">
                <div className="truncate text-[14px] font-semibold">{v.name}</div>
                <p className="mt-0.5 line-clamp-2 min-h-[32px] text-[12px] leading-4 text-muted">{v.description}</p>
              </div>
              <div className="flex items-center justify-between">
                <span className="truncate rounded-md bg-panel-2 px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.14em] text-muted">{v.category}</span>
                {i < 9 ? <span className="font-mono text-[10px] text-dim">{i + 1}</span> : null}
              </div>
            </div>
          )
        })}
        <button
          type="button"
          onClick={onImport}
          className="flex min-h-[236px] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line-strong p-4 text-center text-muted transition-colors hover:border-fg/50 hover:text-fg"
        >
          <span className="grid h-12 w-12 place-items-center rounded-full border border-line-strong">
            <Plus className="h-5 w-5" />
          </span>
          <span className="text-[14px] font-semibold text-fg">{t("importCardTitle")}</span>
          <span className="font-mono text-[11px]">{t("importCardHint")}</span>
        </button>
      </div>
      {voices.length === 0 ? <p className="text-[13px] text-muted">{t("noVoices")}</p> : null}
    </div>
  )
}
