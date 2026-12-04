"use client"

import { useEffect, useRef, useState } from "react"
import { FileAudio, X } from "lucide-react"
import type { TKey } from "@/lib/voice-changer/translations"
import { Button } from "./controls"

type Picked = { kind: "file"; file: File } | { kind: "path"; path: string } | null

function baseName(p: string) {
  return p.split(/[\\/]/).pop() ?? p
}

export function UploadDialog({
  open,
  t,
  onClose,
  onUploadFiles,
  onImportPaths,
}: {
  open: boolean
  t: (k: TKey) => string
  onClose: () => void
  onUploadFiles: (pth: File, index: File | null, name: string) => Promise<boolean>
  onImportPaths: (pth: string, index: string | null, name: string) => Promise<boolean>
}) {
  const [pth, setPth] = useState<Picked>(null)
  const [index, setIndex] = useState<Picked>(null)
  const [name, setName] = useState("")
  const [busy, setBusy] = useState(false)
  const pthInput = useRef<HTMLInputElement>(null)
  const indexInput = useRef<HTMLInputElement>(null)
  const electron = typeof window !== "undefined" ? window.electronAPI : undefined

  useEffect(() => {
    if (!open) {
      setPth(null)
      setIndex(null)
      setName("")
      setBusy(false)
    }
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose()
    if (open) window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open, onClose])

  if (!open) return null

  const label = (p: Picked) => (!p ? null : p.kind === "file" ? p.file.name : baseName(p.path))

  async function browse(kind: "pth" | "index") {
    if (electron) {
      const res = await electron.openFileDialog({
        title: kind === "pth" ? t("modelFile") : t("indexFile"),
        filters: [{ name: kind === "pth" ? "RVC model" : "FAISS index", extensions: [kind] }],
      })
      if (res.canceled || !res.filePaths.length) return
      // A multi-selection may contain both files; route each by extension
      for (const p of res.filePaths) {
        if (p.toLowerCase().endsWith(".pth")) {
          setPth({ kind: "path", path: p })
          if (!name) setName(baseName(p).replace(/\.pth$/i, ""))
        } else if (p.toLowerCase().endsWith(".index")) setIndex({ kind: "path", path: p })
      }
    } else {
      ;(kind === "pth" ? pthInput : indexInput).current?.click()
    }
  }

  async function submit() {
    if (!pth) return
    setBusy(true)
    let ok = false
    if (pth.kind === "path") {
      ok = await onImportPaths(pth.path, index?.kind === "path" ? index.path : null, name)
    } else {
      ok = await onUploadFiles(pth.file, index?.kind === "file" ? index.file : null, name)
    }
    setBusy(false)
    if (ok) onClose()
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-6" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-labelledby="import-title" className="w-full max-w-[460px] rounded-2xl border border-line bg-panel p-5 shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="import-title" className="text-[17px] font-semibold">{t("importTitle")}</h2>
            <p className="mt-1 text-[12px] leading-5 text-muted">{t("importSub")}</p>
          </div>
          <button type="button" aria-label={t("cancel")} onClick={onClose} className="grid h-7 w-7 place-items-center rounded text-muted hover:text-fg">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-5 flex flex-col gap-3">
          {[
            { kind: "pth" as const, title: t("modelFile"), value: label(pth) },
            { kind: "index" as const, title: t("indexFile"), value: label(index) },
          ].map((row) => (
            <div key={row.kind} className="flex items-center gap-3 rounded-lg border border-line bg-panel-2 p-3">
              <FileAudio className="h-4 w-4 shrink-0 text-muted" />
              <div className="min-w-0 flex-1">
                <div className="text-[12px] text-muted">{row.title}</div>
                <div className="truncate font-mono text-[12px]">{row.value ?? "—"}</div>
              </div>
              <Button onClick={() => browse(row.kind)}>{t("browse")}</Button>
            </div>
          ))}
          <input ref={pthInput} type="file" accept=".pth" className="hidden" onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) { setPth({ kind: "file", file: f }); if (!name) setName(f.name.replace(/\.pth$/i, "")) }
          }} />
          <input ref={indexInput} type="file" accept=".index" className="hidden" onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) setIndex({ kind: "file", file: f })
          }} />
          <label className="flex flex-col gap-1.5 text-[12px] text-muted">
            {t("modelName")}
            <input
              id="model-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={96}
              className="h-9 rounded-lg border border-line bg-panel-2 px-3 text-[13px] text-fg outline-none focus:border-line-strong"
            />
          </label>
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <Button onClick={onClose}>{t("cancel")}</Button>
          <Button variant="primary" onClick={submit} disabled={!pth || busy}>
            {busy ? t("importing") : t("import")}
          </Button>
        </div>
      </div>
    </div>
  )
}
