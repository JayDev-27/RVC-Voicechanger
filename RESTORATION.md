# Restoration status

The original repository lived on the `satiricalguru` GitHub account, which was suspended, and the local copy was deleted. This tree was rebuilt on 2026-12-04 from three sources:

- **The Claude Code session transcript** of the v1.1.0/v1.1.1 work. It logged the full original text of several files, every file written in that session, and every patch applied. Original files were extracted, then each patch was replayed in order.
- **The published landing-page artifact**, which still held the final site, the four app screenshots, the voice samples and the favicons.
- **Upstream Applio** (MIT) for `app/backend/rvc/lib/algorithm`, which the app vendored unchanged.

## Restored exactly

| Area | Files |
|:--|:--|
| Backend | `main.py`, `app/backend/models_manager.py`, `app/backend/config_manager.py` (all v1.1.1 fixes applied) |
| RVC model code | `app/backend/rvc/lib/algorithm/**` (from Applio `main`) |
| Electron | `electron/main.js`, `electron/preload.js` |
| Packaging | `package.json`, `requirements.txt`, `scripts/bundle-python.mjs`, `scripts/after-pack.js`, `.github/workflows/release.yml` |
| UI fragments | `ui/app/layout.tsx`, `ui/types/electron.d.ts`, `ui/next.config.mjs`, `ui/public/*` icons |
| Website | `site/index.html` (final), `site/assets/**`, `docs/` (GitHub Pages build), `scripts/build-site.mjs` |
| Brand | `assets/brand/*.svg` (regenerated; byte-identical to the published favicon), `assets/icon.png`, `assets/icon.icns`, `assets/icon-win.png` |
| Docs | `README.md`, `LICENSE`, `docs/release-notes/v1.1.0.md`, `v1.1.1.md`, README media in `assets/readme/` (re-captured from the restored site) |

All links now point to `JayDev-27/RVC-Voicechanger` and `jaydev-27.github.io/RVC-Voicechanger`.

## Still missing (never printed in full, so not recoverable)

- `app/backend/engine.py`: the real-time audio engine (sounddevice duplex stream, DSP rack, AI chunk queue, monitor output)
- `app/backend/rvc_pipeline.py`: HuBERT feature extraction, FCPE/RMVPE pitch, FAISS retrieval, synthesizer inference with SOLA overlap-add
- The Next.js UI source under `ui/` (page, voice-changer components, `lib/voice-changer/*`, styles, `package.json`, lockfile) and therefore the built `app/frontend/`
- `electron/downloader.html` (first-run setup window)
- `models.zip`, the five bundled voice models, which were a release asset on the suspended account. `electron/main.js` now expects it at `https://github.com/JayDev-27/RVC-Voicechanger/releases/download/v1.0.0/models.zip`.

Until these are rebuilt, the desktop app can't be built or run from this repo. The website, README and release workflow are complete.
