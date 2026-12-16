export type GoalStatus = 'active' | 'paused' | 'done' | 'dropped'
export type GoalLink = {
  entry_id: number
  status: 'suggested' | 'confirmed'
  score: number | null
  created_at: string
  preview: string
}
export type Goal = {
  id: number
  title: string
  why: string
  area: string
  target_date: string | null
  status: GoalStatus
  next_step: string
  source_fact_id: number | null
  links: GoalLink[]
  progress: { linked_entries: number; suggested_links: number; last_activity: string | null }
}
export type GoalSuggestion = { fact_id: number; title: string; mentions: number; area: string }
export const GOAL_STATUSES: GoalStatus[] = ['active', 'paused', 'done', 'dropped']
