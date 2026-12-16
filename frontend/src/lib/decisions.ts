export type Future = { option: string; went_well: string; was_hard: string; advice: string }
export type TwoFuturesResult = {
  question: string
  options: string[]
  futures: Future[]
  summary: { values: string[]; risks: string[]; find_out_first: string[] }
  gut_question: string
}
export type Followup = {
  id: number
  decision_id: number
  due_at: string
  answered_at?: string | null
  outcome?: string | null
  matched_expectation?: number | null
  question?: string
  chosen?: string
}
export type Decision = {
  id: number
  question: string
  options: string[]
  chosen: string
  reason: string
  feeling: string
  expectation: string
  confidence: number | null
  created_at: string
  follow_up_dates: string[]
  followups: Followup[]
}
export type Patterns = {
  available: boolean
  checked: number
  needed: number
  avg_confidence?: number | null
  avg_matched?: number
  tendency?: 'optimistic' | 'pessimistic' | 'balanced'
}
/** One tint per option, so each future self looks a little different. */
export const OPTION_TINTS = ['#7c9cff', '#f2a65a', '#5ac8a8']
