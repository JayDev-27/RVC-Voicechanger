export type Voice = {
  id: string
  name: string
  icon: string
  category: string
  description: string
  source: "system" | "rvc" | "custom"
  path: string | null
  index: string | null
  size_mb: number
  speaker: string
  version: string
  sample_rate: number | null
  training_steps: number | null
  has_index: boolean
  bridge_pitch: number
  image: string | null
  is_favorite?: boolean
  active?: boolean
  image_custom?: boolean
}

export type AudioDevice = {
  index: number
  name: string
  hostapi: string
  channels: number
  default_samplerate: number
  is_default: boolean
}

export type Devices = {
  inputs: AudioDevice[]
  outputs: AudioDevice[]
  default_input: number | null
  default_output: number | null
}

/** Persisted settings (mirrors app/backend/config_manager.py). */
export type Config = {
  selected_voice: string
  input_device: number | null
  output_device: number | null
  monitor_device: number | null
  input_volume: number
  output_volume: number
  monitor_mix: number
  pitch_semitones: number
  reverb_room: number
  reverb_damping: number
  noise_gate_db: number
  compressor_ratio: number
  index_rate: number
  protect: number
  filter_radius: number
  hear_myself: boolean
  voice_changer_enabled: boolean
  sample_rate: number
  buffer_size: number
  favorites: string[]
  theme: "dark" | "light"
  language?: Lang
  rvc_f0_method: "fcpe" | "rmvpe"
  rvc_mode: "dsp" | "ai"
  rvc_chunk_ms: number
  onboarding_completed: boolean
  version: string
}

/** Live engine state (mirrors AudioEngine.get_status). */
export type EngineStatus = {
  running: boolean
  sample_rate: number
  buffer_size: number
  latency_ms: number
  input_level: number
  output_level: number
  waveform: number[]
  drops: number
  backend: "bypass" | "dsp" | "ai"
  voice_changer_enabled: boolean
  hear_myself: boolean
  rvc_mode: "dsp" | "ai"
  rvc_enabled: boolean
  rvc_loaded: boolean
  rvc_loading: boolean
  rvc_ready: boolean
  rvc_infer_ms: number
  rvc_chunk_ms: number
  selected_voice: string
  voice_name: string
  pitch_semitones: number
  input_device: number | null
  output_device: number | null
  monitor_device: number | null
  error: string | null
}

export type SoundboardSound = {
  id: string
  name: string
  filename: string
  url: string
}

export type View = "voicebox" | "library" | "voicelab" | "soundboard" | "settings"

export type LibraryJob = {
  state: "queued" | "downloading" | "installing" | "installed" | "error"
  progress?: number
  error?: string | null
}

export type LibraryEntry = {
  id: string
  voice_id: string
  name: string
  category: string
  series: string
  description: string
  size_mb: number
  starter: boolean
  source: string
  page: string
  installed: boolean
  image: string | null
  job: LibraryJob | null
}
export type Lang = "en" | "ja" | "zh"

export type Collection =
  | { kind: "all" }
  | { kind: "favorites" }
  | { kind: "mine" }
  | { kind: "category"; name: string }
