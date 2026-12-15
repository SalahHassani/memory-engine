// Importers (Phase 2 step 6).
export const SOURCES = ['whatsapp', 'telegram', 'notes', 'mbox', 'keep'] as const
export type Source = (typeof SOURCES)[number]
export const ACCEPT: Record<Source, string> = {
  whatsapp: '.txt,.zip',
  telegram: '.json,.zip',
  notes: '.txt,.md,.markdown,.zip',
  mbox: '.mbox,.mbx,.zip',
  keep: '.zip,.json',
}
export type Preview = {
  token: string
  source: Source
  kind: 'chat' | 'docs'
  messages: number
  date_from: string | null
  date_to: string | null
  files: { read: number; skipped: number }
  owner: string | null
  senders: { key: string; name: string; count: number; me: boolean }[]
  people: string[]
  counts: Record<string, number>
  kept: number
  sample: { context: string | null; text: string }[]
}
export type ImportJob = {
  id: number
  created_at: string
  source: Source
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  file_names: string[]
  date_from: string | null
  date_to: string | null
  counts: Record<string, number>
  entries_created: number
  original_media_id: string | null
  error: string | null
  progress: number
  progress_note: string | null
}
export const COUNT_KEYS = [
  'mine',
  'context',
  'others_dropped',
  'not_mine',
  'too_short',
  'media',
  'deleted',
  'system',
] as const
