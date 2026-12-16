// Coverage map + Interview mode (Phase 2 step 5).
export type Area = {
  area: string
  label: string
  approved: number
  pending: number
  level: number // 0..1 toward a balanced first dataset
  weak: boolean
}
export type Coverage = { target_per_area: number; areas: Area[]; weakest: string[] }
export type Question = {
  id: number
  area: string
  text: string
  language: string
  source: 'bank' | 'model' | 'followup'
  answered_at: string | null
  skipped: number
  entry_id: number | null
}
