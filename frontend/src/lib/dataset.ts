// Shared types and helpers for the Dataset screen.
export type Example = {
  id: number
  uid: string
  created_at: string
  messages: { role: string; content: string }[]
  type: string
  topic: string
  language: string
  generator: string
  quality: number
  quality_detail: { problems?: string[]; faithful?: number; voice?: number }
  status: 'pending' | 'approved' | 'rejected'
  reject_reason: string | null
  edited: boolean
  split: string
  source_entry_id: number | null
  source_kind: string
  source: { id: number; created_at: string; kind: string; text: string } | null
  origin_quality?: 'own_words' | 'light_edit' | 'generated'
  gold?: number | boolean
  batch?: string
}

export type Stats = {
  pending: number
  approved: number
  rejected: number
  edited: number
  milestone: number
  progress: number
  topic_balance: { topic: string; approved: number }[]
  reviewed_today: number
  daily_target: number
}

export const TYPES = ['opinion', 'decision', 'habit', 'value', 'style', 'story', 'correction', 'knowledge']
export const TOPICS = [
  'work',
  'family',
  'relationships',
  'friends',
  'health',
  'money',
  'learning',
  'values',
  'humor',
  'culture',
  'opinions',
  'decisions',
  'childhood',
  'daily_life',
  'other',
]

export const question = (e: Example) => e.messages.find((m) => m.role === 'user')?.content ?? ''
export const answer = (e: Example) => e.messages.find((m) => m.role === 'assistant')?.content ?? ''
