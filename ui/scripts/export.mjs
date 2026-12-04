// Copies the static export (ui/out) to app/frontend, which the Python backend
// serves. Next/Turbopack won't write outside the project folder directly.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ui = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const src = path.join(ui, 'out')
const dest = path.join(ui, '..', 'app', 'frontend')
if (!fs.existsSync(path.join(src, 'index.html'))) throw new Error('No static export found in ui/out')
fs.rmSync(dest, { recursive: true, force: true })
fs.cpSync(src, dest, { recursive: true })
console.log(`Copied UI export to ${path.relative(path.join(ui, '..'), dest)}`)
