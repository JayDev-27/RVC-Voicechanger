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

## Voices
The original bundled `models.zip` was not recovered. Since 1.3.0, voices come from the in-app Voice Library (`app/backend/voice_library.py`), which downloads models from Hugging Face; a starter pack installs on first launch.
