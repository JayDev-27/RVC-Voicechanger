"use client"

import type { ReactNode } from "react"
import { useEffect, useState } from "react"
import { assetUrl } from "@/lib/voice-changer/backend-api"
import type { Voice } from "@/lib/voice-changer/types"

export function cn(...parts: Array<string | false | null | undefined>) {
  return parts.filter(Boolean).join(" ")
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <section className={cn("rounded-xl border border-line bg-panel", className)}>{children}</section>
}

export function Eyebrow({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="eyebrow">{children}</span>
      {right ? <span className="eyebrow">{right}</span> : null}
    </div>
  )
}

export function SliderRow({
  id,
  label,
  value,
  min,
  max,
  step = 1,
  unit,
  format,
  disabled,
  onChange,
}: {
  id: string
  label: string
  value: number
  min: number
  max: number
  step?: number
  unit?: string
  format?: (v: number) => string
  disabled?: boolean
  onChange: (v: number) => void
}) {
  const pct = ((value - min) / (max - min)) * 100
  return (
    <div className="flex flex-col gap-0.5">
      <div className="flex items-baseline justify-between text-[12.5px]">
        <label htmlFor={id} className="text-fg/90">
          {label}
        </label>
        <span className="font-mono text-[12px] tabular-nums">
          {format ? format(value) : value}
          {unit ? <span className="ml-0.5 text-dim">{unit}</span> : null}
        </span>
      </div>
      <input
        id={id}
        type="range"
        className="slider"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        style={{ ["--pct" as string]: `${Math.max(0, Math.min(100, pct))}%` }}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </div>
  )
}

export function Switch({
  id,
  checked,
  onChange,
  label,
}: {
  id: string
  checked: boolean
  onChange: (v: boolean) => void
  label: string
}) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative h-[22px] w-[40px] shrink-0 rounded-full border transition-colors",
        checked ? "border-inv-bg bg-inv-bg" : "border-line-strong bg-track",
      )}
    >
      <span
        className={cn(
          "absolute top-[2px] h-4 w-4 rounded-full transition-all",
          checked ? "left-[20px] bg-inv-fg" : "left-[2px] bg-fg/70",
        )}
      />
    </button>
  )
}

export function SelectField<T extends string | number>({
  id,
  label,
  value,
  options,
  onChange,
  icon,
}: {
  id: string
  label: string
  value: T
  options: Array<{ value: T; label: string }>
  onChange: (v: T) => void
  icon?: ReactNode
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="flex items-center gap-1.5 text-[12px] text-muted">
        {icon}
        {label}
      </label>
      <select
        id={id}
        className="select h-9 w-full truncate rounded-lg border border-line bg-panel-2 pl-3 pr-8 text-[13px] text-fg outline-none hover:border-line-strong"
        value={String(value)}
        onChange={(e) => {
          const raw = e.target.value
          const match = options.find((o) => String(o.value) === raw)
          if (match) onChange(match.value)
        }}
      >
        {options.map((o) => (
          <option key={String(o.value)} value={String(o.value)}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  )
}

export function Button({
  children,
  onClick,
  variant = "ghost",
  className,
  disabled,
  type = "button",
  title,
}: {
  children: ReactNode
  onClick?: () => void
  variant?: "primary" | "ghost"
  className?: string
  disabled?: boolean
  type?: "button" | "submit"
  title?: string
}) {
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "inline-flex h-9 items-center justify-center gap-2 rounded-lg px-3.5 text-[13px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary"
          ? "bg-inv-bg text-inv-fg hover:opacity-90"
          : "border border-line bg-panel-2 text-fg hover:border-line-strong",
        className,
      )}
    >
      {children}
    </button>
  )
}

/** Voice artwork: scraped image when available, otherwise a monogram tile. */
export function VoiceAvatar({ voice, size = 56 }: { voice: Voice | null | undefined; size?: number }) {
  const [src, setSrc] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let alive = true
    setFailed(false)
    assetUrl(voice?.image).then((u) => alive && setSrc(u))
    return () => {
      alive = false
    }
  }, [voice?.image])

  const label = voice?.id === "original" ? "MIC" : (voice?.icon || voice?.name?.slice(0, 3) || "RVC").toUpperCase()
  return (
    <div
      className="relative shrink-0 overflow-hidden rounded-xl border border-line bg-gradient-to-br from-panel-2 to-bg"
      style={{ width: size, height: size }}
    >
      {src && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" className="h-full w-full object-cover" onError={() => setFailed(true)} />
      ) : (
        <span className="absolute inset-0 grid place-items-center font-mono text-[11px] font-semibold tracking-[0.2em] text-fg/80">
          {label}
        </span>
      )}
    </div>
  )
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="min-w-[72px] rounded-lg border border-line bg-panel-2 px-3 py-2">
      <div className="eyebrow">{label}</div>
      <div className="mt-1 font-mono text-[15px] tabular-nums">{value}</div>
    </div>
  )
}
