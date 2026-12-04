"use client"

import { Check, Download, ExternalLink, Loader2, RotateCcw, Trash2 } from "lucide-react"
import type { LibraryEntry, Voice } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { Button, Card, VoiceAvatar, cn } from "./controls"

function asVoice(e: LibraryEntry): Voice {
  return {
    id: e.voice_id, name: e.name, image: e.image,
    icon: e.name.split(" ").slice(0, 3).map((w) => w[0]).join(""),
  } as Voice
}

export function LibraryView({
  entries,
  selectedVoice,
  t,
  onInstall,
  onRemove,
  onUse,
}: {
  entries: LibraryEntry[]
  selectedVoice?: string
  t: (k: TKey) => string
  onInstall: (e: LibraryEntry) => void
  onRemove: (e: LibraryEntry) => void
  onUse: (e: LibraryEntry) => void
}) {
  const groups = Array.from(new Set(entries.map((e) => e.category)))

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <div>
        <div className="eyebrow">{t("libraryEyebrow")}</div>
        <h1 className="mt-2 text-[28px] font-semibold tracking-tight">{t("libraryTitle")}</h1>
        <p className="mt-1.5 max-w-[70ch] text-[13px] text-muted">{t("librarySub")}</p>
        <p className="mt-1 text-[11px] text-dim">{t("libraryNote")}</p>
      </div>

      {groups.map((group) => (
        <section key={group} className="flex flex-col gap-3">
          <div className="flex items-baseline justify-between">
            <h2 className="text-[15px] font-semibold">{group}</h2>
            <span className="font-mono text-[10px] text-dim">
              {entries.filter((e) => e.category === group && e.installed).length}/{entries.filter((e) => e.category === group).length} {t("installed").toLowerCase()}
            </span>
          </div>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(220px,1fr))] gap-3">
            {entries
              .filter((e) => e.category === group)
              .map((e) => {
                const job = e.job
                const busy = job && ["queued", "downloading", "installing"].includes(job.state)
                const pct = Math.round((job?.progress ?? 0) * 100)
                const active = selectedVoice === e.voice_id
                return (
                  <Card key={e.id} className={cn("flex flex-col gap-3 p-3.5", active && "border-fg/60")}>
                    <div className="flex items-start gap-3">
                      <VoiceAvatar voice={asVoice(e)} size={56} />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-[14px] font-semibold">{e.name}</span>
                          {e.starter ? (
                            <span className="rounded-full border border-line px-1.5 py-px font-mono text-[8px] uppercase tracking-[0.14em] text-dim">{t("starterTag")}</span>
                          ) : null}
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[12px] leading-4 text-muted">{e.description}</p>
                        <div className="mt-1 flex items-center gap-2 font-mono text-[10px] text-dim">
                          <span>{e.size_mb} MB</span>
                          <a href={e.page} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-0.5 hover:text-fg">
                            {t("viewSource")} <ExternalLink className="h-2.5 w-2.5" />
                          </a>
                        </div>
                      </div>
                    </div>

                    {busy ? (
                      <div className="flex flex-col gap-1.5" aria-live="polite">
                        <div className="h-1 overflow-hidden rounded-full bg-track">
                          <div className="h-full rounded-full bg-fg transition-all" style={{ width: `${job?.state === "queued" ? 0 : Math.max(4, pct)}%` }} />
                        </div>
                        <div className="flex items-center gap-1.5 font-mono text-[10px] text-muted">
                          <Loader2 className="h-3 w-3 animate-spin" />
                          {job?.state === "queued" ? t("queued") : job?.state === "installing" ? t("installingVoice") : `${t("downloadingVoice")} ${pct}%`}
                        </div>
                      </div>
                    ) : e.installed ? (
                      <div className="flex gap-2">
                        <Button variant={active ? "ghost" : "primary"} className="flex-1" onClick={() => onUse(e)} disabled={active}>
                          <Check className="h-3.5 w-3.5" />
                          {active ? t("installed") : t("use")}
                        </Button>
                        <Button onClick={() => onRemove(e)} title={t("remove")}>
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    ) : (
                      <div className="flex flex-col gap-1.5">
                        <Button variant="primary" onClick={() => onInstall(e)}>
                          {job?.state === "error" ? <RotateCcw className="h-3.5 w-3.5" /> : <Download className="h-3.5 w-3.5" />}
                          {job?.state === "error" ? t("retry") : t("install")}
                        </Button>
                        {job?.state === "error" && job.error ? <p className="line-clamp-2 text-[11px] text-danger">{job.error}</p> : null}
                      </div>
                    )}
                  </Card>
                )
              })}
          </div>
        </section>
      ))}
    </div>
  )
}
