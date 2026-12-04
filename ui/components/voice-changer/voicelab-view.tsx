"use client"

import { useRef } from "react"
import { Cpu, ImageUp, RotateCcw, Sparkles, Wand2 } from "lucide-react"
import type { EngineStatus, Voice } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { Button, Card, Eyebrow, Stat, VoiceAvatar, cn } from "./controls"

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-line bg-panel-2 px-3 py-2.5">
      <div className="eyebrow">{label}</div>
      <div className="mt-1 truncate text-[13px]" title={value}>
        {value}
      </div>
    </div>
  )
}

export function VoiceLabView({
  voice,
  status,
  t,
  setMode,
  autoTune,
  onImage,
  onResetImage,
}: {
  voice: Voice | null
  status: EngineStatus | null
  t: (k: TKey) => string
  setMode: (m: "dsp" | "ai") => void
  autoTune: () => void
  onImage: (file: File) => void
  onResetImage: () => void
}) {
  const fileInput = useRef<HTMLInputElement>(null)
  const hasModel = !!voice?.path
  const mode = status?.rvc_mode ?? "dsp"
  // Checkpoints store the rate either as a number (48000) or a string ("48k")
  const rawSr = voice?.sample_rate as number | string | null | undefined
  const sr = !rawSr ? "—" : Number.isFinite(Number(rawSr)) ? `${Math.round(Number(rawSr) / 1000)}k` : String(rawSr)

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div>
        <div className="eyebrow">{t("voicelabEyebrow")}</div>
        <h1 className="mt-2 text-[28px] font-semibold tracking-tight">{t("voicelabTitle")}</h1>
        <p className="mt-1.5 max-w-[60ch] text-[13px] text-muted">{t("voicelabSub")}</p>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card className="flex flex-col gap-4 p-5">
          <Eyebrow>{t("activeVoice")}</Eyebrow>
          <div className="flex items-center gap-4">
            <VoiceAvatar voice={voice} size={72} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-[20px] font-semibold">{voice?.name ?? "Original"}</div>
              <div className="text-[13px] text-muted">{voice?.description}</div>
              {voice && voice.id !== "original" ? (
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button onClick={() => fileInput.current?.click()}>
                    <ImageUp className="h-3.5 w-3.5" />
                    {t("changeImage")}
                  </Button>
                  {voice.image_custom ? (
                    <Button onClick={onResetImage}>
                      <RotateCcw className="h-3.5 w-3.5" />
                      {t("resetImage")}
                    </Button>
                  ) : null}
                  <input
                    ref={fileInput}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) onImage(f)
                      e.target.value = ""
                    }}
                  />
                </div>
              ) : null}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Field label={t("source")} value={voice?.source ?? "system"} />
            <Field label={t("speaker")} value={voice?.speaker ?? "—"} />
            <Field label={t("version")} value={voice?.version ?? "—"} />
            <Field label={t("sampleRate")} value={sr} />
            <Field label={t("index")} value={voice?.has_index ? t("attached") : t("none")} />
            <Field label={t("size")} value={voice?.size_mb ? `${voice.size_mb} MB` : "—"} />
          </div>
        </Card>

        <Card className="flex flex-col gap-4 p-5">
          <Eyebrow right={status?.backend === "ai" ? "RVC · AI" : status?.backend === "bypass" ? "BYPASS" : "DSP · PEDALBOARD"}>{t("engineMode")}</Eyebrow>
          <div className="grid grid-cols-2 gap-2">
            {[
              { id: "dsp" as const, icon: Cpu, title: t("dspTitle"), desc: t("dspDesc"), disabled: false },
              { id: "ai" as const, icon: Sparkles, title: t("aiTitle"), desc: hasModel ? t("aiDesc") : t("aiNeedsModel"), disabled: !hasModel },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                disabled={m.disabled}
                aria-pressed={mode === m.id}
                onClick={() => setMode(m.id)}
                className={cn(
                  "flex flex-col gap-2 rounded-xl border p-4 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                  mode === m.id ? "border-inv-bg bg-inv-bg text-inv-fg" : "border-line bg-panel-2 hover:border-line-strong",
                )}
              >
                <m.icon className="h-4 w-4" />
                <span className="text-[14px] font-semibold">{m.title}</span>
                <span className={cn("text-[12px] leading-4", mode === m.id ? "opacity-70" : "text-muted")}>{m.desc}</span>
              </button>
            ))}
          </div>
          <div className="rounded-xl border border-line p-3">
            <Eyebrow right={`${Math.round(status?.latency_ms ?? 0)} ms / ${Math.round(status?.rvc_infer_ms ?? 0)} ms infer`}>
              {t("realtimeStatus")}
            </Eyebrow>
            <div className="mt-2 grid grid-cols-3 gap-2">
              <Stat label={t("sample")} value={`${Math.round((status?.sample_rate ?? 48000) / 1000)}k`} />
              <Stat label={t("buffer")} value={status?.buffer_size ?? 512} />
              <Stat label={t("drops")} value={status?.drops ?? 0} />
            </div>
          </div>
          <Button onClick={autoTune} disabled={!hasModel} title={hasModel ? `${voice?.bridge_pitch ?? 0} st` : undefined}>
            <Wand2 className="h-4 w-4" />
            {t("autoTune")}
            {hasModel ? <span className="font-mono text-[11px] text-muted">{(voice?.bridge_pitch ?? 0) > 0 ? "+" : ""}{voice?.bridge_pitch ?? 0} st</span> : null}
          </Button>
        </Card>
      </div>
    </div>
  )
}
