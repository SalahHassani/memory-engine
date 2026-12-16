// Types for the My Model page (Phase 4).
export type Level = 'green' | 'amber' | 'red'

export type ReadinessCheck = {
  id: string
  status: Level
  text: string
  key: string
  n?: number
  topic?: string
  share?: number
  weak?: string[]
  excluded?: number
  ids?: number[]
}

export type Readiness = {
  verdict: { level: Level; text: string; key: string; days: number | null; n?: number }
  checks: ReadinessCheck[]
  counts: {
    train: number
    eval: number
    excluded_claude: number
    by_type: Record<string, number>
    by_topic: Record<string, number>
    by_language: Record<string, number>
  }
  pace_per_day: number
  thresholds: { trial: number; recommended: number; eval: number }
  estimate: {
    train_tokens: number
    local_gpu: { minutes: number; cost_eur: number }
    rented_gpu: { minutes: number; cost_eur: number }
    cpu_trial: { minutes: number[]; cost_eur: number; note: string }
  }
  include_claude: boolean
  terms_note: string
}

export type CatalogueModel = {
  id: string
  name: string
  hf_repo: string
  params_b: number
  license: string
  license_url: string
  license_note: string
  gated: boolean
  languages: string[]
  vram_train_gb: number
  ram_run_gb: number
  experimental?: boolean
  cpu_trial?: boolean
  notes?: string
  can_run: boolean
  can_train_local: boolean
  can_cpu_trial: boolean
  run_reason: string
  train_reason: string
  estimate: { local_gpu: { minutes: number }; rented_gpu: { minutes: number; cost_eur: number } }
}

export type Catalogue = {
  hardware: { gpus: { name: string; vram_gb: number }[]; ram_gb: number; cpus: number; best_vram_gb: number }
  default: string
  recommended: string
  models: CatalogueModel[]
}

export type LossPoint = { step: number; loss?: number; eval_loss?: number }

export type TrainingRun = {
  id: number
  model_id: number | null
  base_model: string
  target: 'local' | 'cpu' | 'rented'
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  progress: number
  loss: LossPoint[]
  message: string | null
  eta_s: number | null
  started_at: string
  finished_at: string | null
  cpu_trial: boolean
  counts: { train_examples?: number; eval_examples?: number }
  excluded_claude: number
}

export type RunsView = { runs: TrainingRun[]; environment: { installed: boolean } }
