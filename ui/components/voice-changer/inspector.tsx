"use client"

import { CheckCircle2, Loader2, Mic, Sparkles, Volume2 } from "lucide-react"
import type { Config, EngineStatus, Voice } from "@/lib/voice-changer/types"
import type { TKey } from "@/lib/voice-changer/translations"
import { Card, Eyebrow, SliderRow, VoiceAvatar } from "./controls"

export function Inspector({
  voice,
  config,
  status,
  t,
  setPitch,
  setConfig,
}: {
  voice: Voice | null
  config: Config | null
  status: EngineStatus | null
  t: (k: TKey) => string
  setPitch: (v: number) => void
  setConfig: (key: keyof Config, value: number) => void
}) {
  const running = !!status?.running
  const loading = !!status?.rvc_loading
  const isOriginal = !voice || voice.id === "original"
  const aiActive = status?.backend === "ai"
  const stateLabel = isOriginal ? t("dryInput") : loading ? t("loadingModel") : status?.rvc_loaded ? t("modelLoaded") : t("dspOnly")
  const c = config

  return (
    <aside className="flex w-[268px] shrink-0 flex-col gap-3 overflow-y-auto border-l border-line p-3">
      <Card className="flex flex-col gap-2.5 p-3.5">
        <Eyebrow right={running ? t("live") : t("idle")}>{t("liveVoice")}</Eyebrow>
        <div className="flex items-center gap-3">
          <VoiceAvatar voice={voice} size={48} />
          <div className="min-w-0">
            <div className="truncate text-[15px] font-semibold">{voice?.name ?? "Original"}</div>
            <div className="truncate text-[12px] text-muted">
              {voice?.category ?? "No Effect"}
              {voice && voice.id !== "original" ? ` · ${voice.speaker}` : ""}
            </div>
            <div className="mt-0.5 font-mono text-[10px] text-dim tabular-nums">
              {Math.round(status?.latency_ms ?? 0)} ms · {Math.round(status?.rvc_infer_ms ?? 0)} ms infer
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2 rounded-lg border border-line bg-panel-2 px-3 py-2 text-[12px]">
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : aiActive ? <Sparkles className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
          {stateLabel}
        </div>
      </Card>

      {c ? (
        <Card className="flex flex-col gap-2 p-3.5">
          <Eyebrow>{t("voiceTuning")}</Eyebrow>
          <SliderRow id="pitch" label={t("pitch")} value={status?.pitch_semitones ?? c.pitch_semitones} min={-24} max={24} step={1} unit="st"
            format={(v) => (v > 0 ? `+${v}` : `${v}`)} onChange={setPitch} />
          <SliderRow id="index" label={t("indexStrength")} value={c.index_rate} min={0} max={1} step={0.01} format={(v) => v.toFixed(2)}
            disabled={isOriginal} onChange={(v) => setConfig("index_rate", v)} />
          <SliderRow id="protect" label={t("protect")} value={c.protect} min={0} max={0.5} step={0.01} format={(v) => v.toFixed(2)}
            disabled={isOriginal} onChange={(v) => setConfig("protect", v)} />
          <SliderRow id="reverb" label={t("reverb")} value={c.reverb_room} min={0} max={1} step={0.01} format={(v) => v.toFixed(2)}
            onChange={(v) => setConfig("reverb_room", v)} />
          <SliderRow id="gate" label={t("noiseGate")} value={c.noise_gate_db} min={-80} max={-10} step={1} unit="dB"
            onChange={(v) => setConfig("noise_gate_db", v)} />
          <SliderRow id="comp" label={t("compressor")} value={c.compressor_ratio} min={1} max={20} step={0.5} unit="x"
            format={(v) => v.toFixed(1)} onChange={(v) => setConfig("compressor_ratio", v)} />

          <div className="mt-1 border-t border-line pt-2.5">
            <Eyebrow>{t("levels")}</Eyebrow>
          </div>
          <SliderRow id="in-vol" label={t("inputVolume")} value={c.input_volume} min={0} max={200} step={1} unit="%"
            onChange={(v) => setConfig("input_volume", v)} />
          <SliderRow id="out-vol" label={t("outputVolume")} value={c.output_volume} min={0} max={200} step={1} unit="%"
            onChange={(v) => setConfig("output_volume", v)} />
          <SliderRow id="mon-mix" label={t("monitorMix")} value={c.monitor_mix} min={0} max={100} step={1} unit="%"
            onChange={(v) => setConfig("monitor_mix", v)} />
          <div className="flex items-center justify-between font-mono text-[10px] text-dim">
            <span className="flex items-center gap-1"><Mic className="h-3 w-3" /> {Math.round((status?.input_level ?? 0) * 100)}</span>
            <span className="flex items-center gap-1"><Volume2 className="h-3 w-3" /> {Math.round((status?.output_level ?? 0) * 100)}</span>
          </div>
        </Card>
      ) : null}
    </aside>
  )
}
