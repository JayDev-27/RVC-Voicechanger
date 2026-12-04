"use client"

import { Cpu, Headphones, Mic, Palette, RefreshCw, Sliders, Speaker, Volume2, Keyboard, AudioLines } from "lucide-react"
import type { Config, Devices, EngineStatus, Lang } from "@/lib/voice-changer/types"
import { LANG_LABELS, type TKey } from "@/lib/voice-changer/translations"
import { Button, Card, SelectField, SliderRow, Switch } from "./controls"

function Section({ icon: Icon, title, children }: { icon: typeof Mic; title: string; children: React.ReactNode }) {
  return (
    <Card className="flex flex-col gap-4 p-4">
      <div className="flex items-center gap-2 text-[12px] text-muted">
        <Icon className="h-3.5 w-3.5" />
        <span className="eyebrow">{title}</span>
      </div>
      {children}
    </Card>
  )
}

function deviceLabel(name: string, hostapi: string, channels: number) {
  return `${name}${hostapi ? ` · ${hostapi}` : ""} · ${channels}ch`
}

export function SettingsView({
  config,
  status,
  devices,
  lang,
  t,
  set,
  setPitch,
  rescan,
}: {
  config: Config
  status: EngineStatus | null
  devices: Devices | null
  lang: Lang
  t: (k: TKey) => string
  set: <K extends keyof Config>(key: K, value: Config[K]) => void
  setPitch: (v: number) => void
  rescan: () => void
}) {
  const dev = (list: Devices["inputs"] | undefined) => [
    { value: -1, label: t("systemDefault") },
    ...(list ?? []).map((d) => ({ value: d.index, label: deviceLabel(d.name, d.hostapi, d.channels) })),
  ]

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div>
        <div className="eyebrow">{t("settingsEyebrow")}</div>
        <h1 className="mt-2 text-[28px] font-semibold tracking-tight">{t("settingsTitle")}</h1>
        <p className="mt-1.5 max-w-[70ch] text-[13px] text-muted">{t("settingsSub")}</p>
      </div>

      <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(260px,1fr))]">
        <Section icon={Speaker} title={t("routing")}>
          <SelectField id="input-device" icon={<Mic className="h-3.5 w-3.5" />} label={t("inputDevice")} value={config.input_device ?? -1}
            options={dev(devices?.inputs)} onChange={(v) => set("input_device", v === -1 ? null : v)} />
          <SelectField id="output-device" icon={<Volume2 className="h-3.5 w-3.5" />} label={t("outputDevice")} value={config.output_device ?? -1}
            options={dev(devices?.outputs)} onChange={(v) => set("output_device", v === -1 ? null : v)} />
          <SelectField id="monitor-device" icon={<Headphones className="h-3.5 w-3.5" />} label={t("monitorDevice")} value={config.monitor_device ?? -1}
            options={dev(devices?.outputs)} onChange={(v) => set("monitor_device", v === -1 ? null : v)} />
          <Button onClick={rescan}>
            <RefreshCw className="h-3.5 w-3.5" />
            {t("rescan")}
          </Button>
        </Section>

        <Section icon={Sliders} title={t("levels")}>
          <SliderRow id="s-in" label={t("inputVolume")} value={config.input_volume} min={0} max={200} unit="%" onChange={(v) => set("input_volume", v)} />
          <SliderRow id="s-out" label={t("outputVolume")} value={config.output_volume} min={0} max={200} unit="%" onChange={(v) => set("output_volume", v)} />
          <SliderRow id="s-mon" label={t("monitorMix")} value={config.monitor_mix} min={0} max={100} unit="%" onChange={(v) => set("monitor_mix", v)} />
          <div className="flex items-center justify-between text-[13px]">
            <span>{t("hearMyself")}</span>
            <Switch id="s-hear" label={t("hearMyself")} checked={config.hear_myself} onChange={(v) => set("hear_myself", v)} />
          </div>
          <div className="flex items-center justify-between text-[13px]">
            <span>{t("voiceChanger")}</span>
            <Switch id="s-vc" label={t("voiceChanger")} checked={config.voice_changer_enabled} onChange={(v) => set("voice_changer_enabled", v)} />
          </div>
        </Section>

        <Section icon={Cpu} title={t("audioEngine")}>
          <SelectField id="s-rate" label={t("sampleRate")} value={config.sample_rate}
            options={[{ value: 44100, label: "44.1 kHz" }, { value: 48000, label: "48 kHz" }]} onChange={(v) => set("sample_rate", v)} />
          <SelectField id="s-buffer" label={t("bufferSize")} value={config.buffer_size}
            options={[128, 256, 512, 1024].map((v) => ({ value: v, label: `${v} samples${v <= 256 ? " · low" : v >= 1024 ? " · safe" : ""}` }))}
            onChange={(v) => set("buffer_size", v)} />
          <SelectField id="s-chunk" label={t("aiChunk")} value={config.rvc_chunk_ms}
            options={[256, 320, 384, 512, 768].map((v) => ({ value: v, label: `${v} ms${v === 256 ? " · fast" : v >= 512 ? " · clean" : ""}` }))}
            onChange={(v) => set("rvc_chunk_ms", v)} />
          <SelectField id="s-f0" label={t("f0Method")} value={config.rvc_f0_method}
            options={[{ value: "fcpe", label: "FCPE · fast" }, { value: "rmvpe", label: "RMVPE · accurate" }]}
            onChange={(v) => set("rvc_f0_method", v)} />
          {config.rvc_f0_method === "rmvpe" ? <p className="text-[11px] text-dim">{t("rmvpeMissing")}</p> : null}
        </Section>

        <Section icon={AudioLines} title={t("currentVoice")}>
          <SliderRow id="s-pitch" label={t("pitch")} value={status?.pitch_semitones ?? config.pitch_semitones} min={-24} max={24} unit="st"
            format={(v) => (v > 0 ? `+${v}` : `${v}`)} onChange={setPitch} />
          <SliderRow id="s-index" label={t("indexStrength")} value={config.index_rate} min={0} max={1} step={0.01} format={(v) => v.toFixed(2)} onChange={(v) => set("index_rate", v)} />
          <SliderRow id="s-protect" label={t("protect")} value={config.protect} min={0} max={0.5} step={0.01} format={(v) => v.toFixed(2)} onChange={(v) => set("protect", v)} />
          <SliderRow id="s-damp" label={t("reverbDamping")} value={config.reverb_damping} min={0} max={1} step={0.01} format={(v) => v.toFixed(2)} onChange={(v) => set("reverb_damping", v)} />
        </Section>

        <Section icon={Palette} title={t("appSettings")}>
          <SelectField id="s-theme" label={t("theme")} value={config.theme}
            options={[{ value: "dark" as const, label: t("dark") }, { value: "light" as const, label: t("light") }]} onChange={(v) => set("theme", v)} />
          <SelectField id="s-lang" label={t("language")} value={lang}
            options={(Object.keys(LANG_LABELS) as Lang[]).map((l) => ({ value: l, label: LANG_LABELS[l] }))} onChange={(v) => set("language", v)} />
        </Section>

        <Section icon={Keyboard} title={t("shortcuts")}>
          {[
            [t("scStart"), ["Space"]],
            [t("scSelect"), ["1", "2", "3"]],
            [t("scSearch"), ["⌘", "K"]],
            [t("scSettings"), ["⌘", ","]],
            [t("scMute"), ["M"]],
          ].map(([label, keys]) => (
            <div key={label as string} className="flex items-center justify-between text-[13px]">
              <span className="text-fg/80">{label as string}</span>
              <span className="flex gap-1">
                {(keys as string[]).map((k) => (
                  <kbd key={k} className="min-w-[22px] rounded border border-line bg-panel-2 px-1.5 py-0.5 text-center font-mono text-[11px]">
                    {k}
                  </kbd>
                ))}
              </span>
            </div>
          ))}
        </Section>
      </div>
    </div>
  )
}
