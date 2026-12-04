# Restoration notes

The original repository lived on the `satiricalguru` GitHub account, which was suspended, and the local copy was deleted. Version 1.2.0 restores the project from three sources and rebuilds the rest.

## Restored exactly
Recovered from the Claude Code session transcript (original files plus every logged patch, replayed in order), the published landing-page artifact, and upstream Applio:

- `main.py`, `app/backend/models_manager.py`, `app/backend/config_manager.py`
- `app/backend/rvc/lib/algorithm/**` (Applio, MIT)
- `electron/main.js`, `electron/preload.js`, packaging scripts and the release workflow
- The website (`site/`, `docs/`), brand assets, README, LICENSE and earlier release notes

## Rebuilt (new implementations, same interfaces)
These were never printed in full, so they were rewritten against the restored code's interfaces and the original design notes:

- `app/backend/engine.py`: real-time audio engine
- `app/backend/rvc_pipeline.py`: RVC inference pipeline (contentvec, FCPE/RMVPE, FAISS, SOLA)
- `ui/`: the Next.js interface, matched to the original screenshots
- `electron/downloader.html`: the first-run setup window

## Still missing
- `models.zip`, the five bundled voices. The app works without it. To restore it, upload a zip containing `models/applio/<voice>/<voice>.pth` (+ `.index`) as `models.zip` to a release tagged `v1.0.0` on this repository, and delete `~/.aivoicechanger/.voices-unavailable` on machines that already ran setup.
