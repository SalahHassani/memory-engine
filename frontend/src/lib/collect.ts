// Daily Question + Opinion Cards (Phase 4 step 7).
export type DailyQuestion = {
  id: number
  day: string
  area: string
  area_label: string
  language: string
  text: string
  source: 'bank' | 'local'
  entry_id: number | null
  status: 'open' | 'answered' | 'skipped'
}
export type OpinionCard = {
  id: number
  kind: 'statement' | 'choice'
  text: string
  option_a: string | null
  option_b: string | null
  area: string
  language: string
  origin: 'bank' | 'local'
}
export type CardAnswer = 'agree' | 'disagree' | 'a' | 'b' | 'skip'
export type ProfileItem = {
  card_id: number
  area: string
  area_label: string
  kind: 'statement' | 'choice'
  text: string
  option_a: string | null
  option_b: string | null
  answer: CardAnswer
  label: string
  why: string | null
}
export type Profile = {
  version: number | null
  updated_at: string | null
  count: number
  areas: { area: string; label: string; items: ProfileItem[] }[]
}

/** Keyboard shortcut → answer for a card (← = first/negative, → = second/positive, ↓ = skip). */
export function keyToAnswer(card: Pick<OpinionCard, 'kind'>, key: string): CardAnswer | null {
  if (key === 'ArrowDown') return 'skip'
  if (card.kind === 'statement') return key === 'ArrowRight' ? 'agree' : key === 'ArrowLeft' ? 'disagree' : null
  return key === 'ArrowLeft' ? 'a' : key === 'ArrowRight' ? 'b' : null
}

export type PracticeItem = {
  id: number
  scenario_id: number
  channel: 'email' | 'whatsapp' | 'linkedin' | 'sms' | 'letter'
  channel_label: string
  sender: string
  message: string
  status: 'open' | 'answered' | 'skipped'
  reply: string | null
}
export type PracticeToday = { day: string; items: PracticeItem[]; stats: { answered: number; words: number } }

export type ChapterStatus = 'not_started' | 'in_progress' | 'summary' | 'done'
export type Chapter = {
  key: string
  title: string
  area: string
  total: number
  answered: number
  handled: number
  progress: number
  status: ChapterStatus
  next_index: number | null
  next_question: string | null
  summary: string | null
  summary_draft: string | null
  answers?: {
    id: number
    question_index: number
    question: string
    answer: string | null
    status: 'answered' | 'skipped'
    sensitivity: string
  }[]
}

export type Person = {
  id: number
  role: string
  display_name: string
  notes: string
  source: 'facts' | 'user'
  mentions: number
  asked_at: string | null
}
export type Contradiction = {
  id: number
  kind: 'single_value' | 'opposite'
  question: string
}
