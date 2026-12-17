// Tiny API client. Same-origin only; the session cookie is HttpOnly and every
// state-changing request carries the CSRF token we got when unlocking.
let csrf = ''

export function setCsrf(token: string) {
  csrf = token
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Json = Record<string, unknown> | unknown[]

async function request<T>(method: string, path: string, body?: Json | FormData, raw = false): Promise<T> {
  const headers: Record<string, string> = {}
  if (method !== 'GET') headers['X-CSRF-Token'] = csrf
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  const res = await fetch(path, { method, headers, body: payload, credentials: 'same-origin' })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const j = await res.json()
      detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch {
      /* not json */
    }
    if (res.status === 401 && path !== '/api/auth/unlock') window.dispatchEvent(new Event('me:locked'))
    throw new ApiError(res.status, detail)
  }
  if (raw) return (await res.blob()) as T
  return (await res.json()) as T
}

export const api = {
  get: <T>(p: string) => request<T>('GET', p),
  post: <T>(p: string, b?: Json | FormData) => request<T>('POST', p, b ?? {}),
  patch: <T>(p: string, b: Json) => request<T>('PATCH', p, b),
  put: <T>(p: string, b: Json) => request<T>('PUT', p, b),
  del: <T>(p: string) => request<T>('DELETE', p),
  blob: (p: string, method = 'GET', b?: Json) => request<Blob>(method, p, b, true),
}

// ---- shared types ---------------------------------------------------------
export type Settings = {
  language: 'en' | 'de'
  onboarding_done?: boolean
  spending_cap_eur: number
  autolock_minutes: number
  example_generator: 'claude' | 'local' | 'off'
  redaction_allowed: string[]
  voice_replies: boolean
  tts_engine?: 'piper' | 'browser'
  avatar: { name: string; color: string; accent: string; shape: 'blob' | 'round' | 'tall' }
  large_text: boolean
  user_name: string
  extract_on_save: boolean
  ollama_model: string
  claude_generator_opt_in: boolean
  offline_fallback: boolean
  model_routing?: Partial<
    Record<'chat' | 'extract_facts' | 'documents' | 'weekly_summary', 'claude' | 'local' | 'auto'>
  >
  model_idle_minutes?: number
  use_batch_api?: boolean
  battery_saver?: boolean
  last_backup_at: string | null
  future_years: number
  healthy_use: boolean
  healthy_use_daily_messages: number
  decision_followup_days?: number[]
  vision_model?: string
  photo_keep_location?: boolean
}

export type GeneratorStatus = {
  example_generator: 'claude' | 'local' | 'off'
  ollama_model: string
  claude_generator_opt_in: boolean
  terms_note: string
  ollama: {
    running: boolean
    version: string | null
    models: string[]
    model_ready: boolean
    install_guide: string
    recommended: string[]
  }
}

export type SettingsView = Settings & {
  has_api_key: boolean
  spent_today_eur: number
  models: Record<string, string>
  semantic_search: boolean
  transcription_available: boolean
  redaction_categories: string[]
  terms_note: string
  data_dir: string
}

export type Entry = {
  id: number
  created_at: string
  kind: string
  text: string
  mood: string | null
  media_id: string | null
  status: string
  sensitivity: string
  context?: string | null
  meta?: Record<string, unknown> | null
  tags?: Tag[]
}

/** A chip on an entry (Phase 4 data quality). Suggested ones wait for my OK. */
export type Tag = {
  id: number
  kind: 'topic' | 'person' | 'mood' | 'place' | 'language' | 'time' | 'sensitivity'
  value: string
  status: 'suggested' | 'confirmed'
}

export type Fact = {
  id: number
  subject: string
  relation: string
  object: string
  topic: string
  confidence: number
  status: 'suggested' | 'confirmed' | 'rejected' | 'outdated'
  sensitivity: string
  source_entry_id: number | null
  valid_from: string | null
  valid_to: string | null
  created_at: string
  updated_at: string
  source?: { id: number; created_at: string; text: string } | null
}

export type MemoryRef = { id: string; kind: string; text: string; date: string | null; source_entry_id: number | null }

export type ChatMode = 'companion' | 'me_now' | 'future_me' | 'two_futures'

export type ChatReply = {
  conversation_id: number
  message_id?: number
  mode?: ChatMode
  /** Me Now only: Style Card confidence, averaged with the Twin Score (0-100). */
  sounds_like_you?: number | null
  /** Future Me only: how many years ahead it speaks from. */
  future_years?: number | null
  /** Healthy-use guardrail fired: Future Me suggested stepping away. */
  nudge?: boolean
  reply: string
  mood: Mood
  used_memories: MemoryRef[]
  help: { title: string; lines: string[] } | null
  transcript?: string
  /** A proposed fact correction ("that's wrong, I actually…"); applied only after the user confirms. */
  correction?: { fact_id: number; old: string; new: string; new_object: string } | null
  /** Claude was unreachable and the local model answered (lower quality). */
  offline?: boolean
}

export type Mood = 'neutral' | 'happy' | 'curious' | 'concerned' | 'proud' | 'thoughtful' | 'surprised'

export type Report = {
  day: string
  learned_count: number
  new_facts: { id: number; subject: string; relation: string; object: string; confidence: number; status: string }[]
  entries_today: number
  training_examples: { today: number; total: number; milestone: number }
  streak_days: number
  twin_score?: { score: number | null; last_test: string | null; due: boolean; fooled_rate: number | null }
  maturity?: { score: number; parts: Record<string, number> } // reports saved before Phase 2
  next_milestone: string
  insight: string | null
}
