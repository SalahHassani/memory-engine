// Twin Test (Phase 2 step 7).
export type TwinPoint = {
  id: number
  created_at: string
  finished_at: string | null
  twin_score: number
  auto_score: number | null
  fooled_rate: number | null
  answered: number
  n_items: number
}
export type TwinSummary = {
  score: number | null
  me_now_score?: number | null
  fooled_rate: number | null
  last_test: string | null
  due: boolean
  open_run: { id: number; status: string } | null
  eval_examples: number
  approved_examples: number
  can_start: boolean
  history: TwinPoint[]
}
export type Pair = { item_id: number; question: string; answers: [string, string]; left: number }
export type TwinRun = {
  id: number
  status: 'preparing' | 'ready' | 'done' | 'failed' | 'cancelled'
  n_items: number
  answered: number
  fooled: number
  fooled_rate: number | null
  auto_meaning: number | null
  auto_style: number | null
  auto_facts: number | null
  auto_score: number | null
  twin_score: number | null
  model: string | null
  error: string | null
  progress: number
  next: Pair | null
}
export type PickResult = { fooled: boolean; real_index: number; done: boolean; run: TwinRun; next: Pair | null }
