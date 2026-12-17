import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

const SOURCES = ['journal', 'voice', 'photo', 'life_story', 'opinions', 'practice', 'imports', 'chat'] as const
type Source = (typeof SOURCES)[number]
type Week = { week: string; by_source: Record<Source, number>; total: number }
type Area = { area: string; label: string; approved: number; pending: number; level: number; weak: boolean }
type Suggestion =
  | { kind: 'practice'; area: string; label: string }
  | { kind: 'interview'; area: string; label: string }
  | { kind: 'own_words'; ratio: number }
  | { kind: 'people'; n: number }
export type Health = {
  totals: {
    entries: number
    voice_minutes: number
    photos: number
    approved: number
    own_words_ratio: number | null
    own_words_target: number
  }
  weekly: Week[]
  coverage: { target_per_area: number; areas: Area[]; weakest: string[] }
  people: { total: number; roles: Record<string, number>; untold: number }
  languages: Record<string, number>
  meter: {
    approved: number
    trial: number
    recommended: number
    per_week: number
    weeks_to_trial: number | null
    weeks_to_recommended: number | null
  }
  suggestions: Suggestion[]
}

const ACCENT = 'var(--color-chart-1)'
const LANG_NAMES: Record<string, string> = { en: 'English', de: 'Deutsch' }
function goTo(page: string) {
  window.location.hash = `#/${page}`
}
const pct = (x: number) => `${Math.round(x * 100)}%`

/** How my dataset grows and where it is weak (Phase 4 spec 5). Read-only, one request. */
export function DataHealth() {
  const { t, lang } = useApp()
  const [h, setH] = useState<Health | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api
      .get<Health>('/api/data-health')
      .then(setH)
      .catch((e) => setError(String(e.message ?? e)))
  }, [])

  if (error)
    return (
      <p className="card text-danger-text" role="alert">
        {error}
      </p>
    )
  if (!h) return <p className="muted">{t('common.loading')}</p>

  async function go(s: Suggestion) {
    if (s.kind === 'practice') {
      setBusy(true)
      await api.post('/api/practice/focus', { area: s.area }).catch(() => {})
      setBusy(false)
      goTo('practice')
    } else if (s.kind === 'interview') goTo('interview')
    else if (s.kind === 'own_words') goTo('practice')
    else goTo('people')
  }

  const tot = h.totals
  const own = tot.own_words_ratio
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">{t('health.title')}</h1>

      <section aria-label={t('health.totals')} className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        <Tile label={t('health.entries')} value={tot.entries.toLocaleString(lang)} />
        <Tile label={t('health.voice')} value={tot.voice_minutes.toLocaleString(lang)} />
        <Tile label={t('health.photos')} value={tot.photos.toLocaleString(lang)} />
        <Tile label={t('health.approved')} value={tot.approved.toLocaleString(lang)} />
        <Tile
          label={t('health.ownWords')}
          value={own == null ? '–' : pct(own)}
          note={
            own == null
              ? t('health.ownWordsNone')
              : own >= tot.own_words_target
                ? t('health.ownWordsOk', { target: pct(tot.own_words_target) })
                : t('health.ownWordsLow', { target: pct(tot.own_words_target) })
          }
        />
      </section>

      {h.suggestions.length > 0 && (
        <section className="card space-y-2" aria-labelledby="hs-title">
          <h2 id="hs-title" className="font-medium">
            {t('health.suggestions')}
          </h2>
          <ul className="space-y-2">
            {h.suggestions.map((s, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="flex-1 min-w-48">{suggestionText(s, t)}</span>
                <button className="btn" disabled={busy} onClick={() => go(s)}>
                  {t(`health.go.${s.kind}` as Key)}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Meter m={h.meter} />
      <Growth weeks={h.weekly} />

      <div className="grid md:grid-cols-2 gap-4">
        <section className="card space-y-2" aria-labelledby="hc-title">
          <h2 id="hc-title" className="font-medium">
            {t('health.coverage')}
          </h2>
          <ul className="space-y-1 text-sm">
            {h.coverage.areas.map((a) => (
              <li key={a.area} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-2">
                <span className="truncate">{a.label}</span>
                <span className="h-2 rounded-full bg-[var(--color-line)] overflow-hidden" aria-hidden>
                  <span
                    className="block h-full rounded-full"
                    style={{ width: `${Math.max(2, a.level * 100)}%`, background: ACCENT }}
                  />
                </span>
                <span className="text-right tabular-nums">
                  {a.approved}
                  {a.weak && <span className="sr-only"> {t('health.weak')}</span>}
                  {a.weak && (
                    <span className="ml-1 text-warn-text" aria-hidden title={t('health.weak')}>
                      !
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-xs muted">{t('health.coverageHint', { n: h.coverage.target_per_area })}</p>
        </section>

        <div className="space-y-4">
          <section className="card space-y-2" aria-labelledby="hp-title">
            <h2 id="hp-title" className="font-medium">
              {t('health.people')}
            </h2>
            {h.people.total === 0 ? (
              <p className="text-sm muted">{t('health.peopleNone')}</p>
            ) : (
              <>
                <p className="text-sm">{t('health.peopleCount', { n: h.people.total, untold: h.people.untold })}</p>
                <div className="flex flex-wrap gap-1 text-xs">
                  {Object.entries(h.people.roles).map(([role, n]) => (
                    <span key={role} className="chip">
                      {role === '?' ? t('health.noRole') : role} · {n}
                    </span>
                  ))}
                </div>
              </>
            )}
            <a className="underline text-sm" href="#/people">
              {t('health.openPeople')}
            </a>
          </section>
          <Languages langs={h.languages} />
        </div>
      </div>
    </div>
  )
}

function suggestionText(s: Suggestion, t: ReturnType<typeof useApp>['t']) {
  if (s.kind === 'practice') return t('health.sug.practice', { area: s.label })
  if (s.kind === 'interview') return t('health.sug.interview', { area: s.label })
  if (s.kind === 'own_words') return t('health.sug.own_words', { pct: pct(s.ratio) })
  return t('health.sug.people', { n: s.n })
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="card !p-3">
      <div className="text-xs muted">{label}</div>
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
      {note && <div className="text-xs muted mt-1">{note}</div>}
    </div>
  )
}

function Meter({ m }: { m: Health['meter'] }) {
  const { t, lang } = useApp()
  const fill = Math.min(1, m.approved / m.recommended)
  const trialAt = m.trial / m.recommended
  let pace: string
  if (m.approved >= m.recommended) pace = t('health.paceDone')
  else if (m.weeks_to_recommended == null) pace = t('health.paceNone')
  else if (m.approved >= m.trial) pace = t('health.paceRec', { per: m.per_week, weeks: m.weeks_to_recommended })
  else
    pace = t('health.paceBoth', {
      per: m.per_week,
      trial: m.weeks_to_trial ?? 0,
      weeks: m.weeks_to_recommended,
    })
  return (
    <section className="card space-y-3" aria-labelledby="hm-title">
      <h2 id="hm-title" className="font-medium">
        {t('health.meter')}
      </h2>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={m.recommended}
        aria-valuenow={m.approved}
        aria-label={t('health.meterLabel', { n: m.approved, max: m.recommended })}
        className="relative h-3 rounded-full bg-[var(--color-line)]"
      >
        <div className="h-full rounded-full" style={{ width: `${fill * 100}%`, background: ACCENT }} />
        <div
          className="absolute -top-1 -bottom-1 w-0.5 bg-[var(--color-ink)] opacity-60"
          style={{ left: `${trialAt * 100}%` }}
          aria-hidden
        />
      </div>
      <div className="relative text-xs muted h-4">
        <span className="absolute left-0">0</span>
        <span className="absolute -translate-x-1/2" style={{ left: `${trialAt * 100}%` }}>
          {m.trial} {t('health.trial')}
        </span>
        <span className="absolute right-0">
          {m.recommended.toLocaleString(lang)} {t('health.recommended')}
        </span>
      </div>
      <p className="text-sm">
        <strong className="tabular-nums">{m.approved.toLocaleString(lang)}</strong> {t('health.approvedSoFar')} {pace}
      </p>
      <p className="text-xs muted">{t('health.meterNote')}</p>
    </section>
  )
}

/** Small multiples: one row of weekly bars per source, one hue, shared scale. */
function Growth({ weeks }: { weeks: Week[] }) {
  const { t, lang } = useApp()
  const [table, setTable] = useState(false)
  const max = Math.max(1, ...weeks.flatMap((w) => SOURCES.map((s) => w.by_source[s])))
  const W = 12 * 14
  const H = 28
  const bw = 10
  const label = (w: string) => new Date(w + 'T12:00:00').toLocaleDateString(lang, { day: 'numeric', month: 'short' })
  return (
    <section className="card space-y-3" aria-labelledby="hg-title">
      <div className="flex flex-wrap items-baseline gap-2">
        <h2 id="hg-title" className="font-medium">
          {t('health.growth')}
        </h2>
        <span className="text-xs muted">
          {label(weeks[0].week)} – {label(weeks[weeks.length - 1].week)}
        </span>
        <button className="ml-auto underline text-sm" aria-expanded={table} onClick={() => setTable((v) => !v)}>
          {table ? t('health.asChart') : t('health.asTable')}
        </button>
      </div>
      {table ? (
        <div className="overflow-x-auto">
          <table className="text-xs tabular-nums">
            <thead>
              <tr>
                <th className="text-left pr-3">{t('health.week')}</th>
                {SOURCES.map((s) => (
                  <th key={s} className="px-2 text-right">
                    {t(`health.src.${s}` as Key)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {weeks.map((w) => (
                <tr key={w.week}>
                  <td className="pr-3">{label(w.week)}</td>
                  {SOURCES.map((s) => (
                    <td key={s} className="px-2 text-right">
                      {w.by_source[s]}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ul className="space-y-1">
          {SOURCES.map((s) => {
            const total = weeks.reduce((n, w) => n + w.by_source[s], 0)
            return (
              <li key={s} className="grid grid-cols-[7rem_minmax(0,1fr)_3rem] items-center gap-2 text-sm">
                <span>{t(`health.src.${s}` as Key)}</span>
                <svg
                  viewBox={`0 0 ${W} ${H}`}
                  className="w-full max-w-xl"
                  height={H}
                  preserveAspectRatio="none"
                  role="img"
                  aria-label={t('health.growthRow', { source: t(`health.src.${s}` as Key), n: total })}
                >
                  <line x1={0} x2={W} y1={H - 0.5} y2={H - 0.5} stroke="currentColor" strokeOpacity="0.15" />
                  {weeks.map((w, i) => {
                    const v = w.by_source[s]
                    const bh = v ? Math.max(3, (v / max) * (H - 2)) : 0
                    return (
                      <g key={w.week}>
                        <title>{`${label(w.week)}: ${v}`}</title>
                        <rect x={i * 14} y={0} width={14} height={H} fill="transparent" />
                        {v > 0 && <rect x={i * 14 + 2} y={H - bh} width={bw} height={bh} rx={2} fill={ACCENT} />}
                      </g>
                    )
                  })}
                </svg>
                <span className="text-right tabular-nums muted">{total}</span>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

function Languages({ langs }: { langs: Record<string, number> }) {
  const { t } = useApp()
  const total = Object.values(langs).reduce((a, b) => a + b, 0)
  return (
    <section className="card space-y-2" aria-labelledby="hl-title">
      <h2 id="hl-title" className="font-medium">
        {t('health.languages')}
      </h2>
      {total === 0 ? (
        <p className="text-sm muted">{t('health.languagesNone')}</p>
      ) : (
        <ul className="text-sm space-y-1">
          {Object.entries(langs)
            .sort((a, b) => b[1] - a[1])
            .map(([lang, n]) => (
              <li key={lang} className="flex justify-between">
                <span>{LANG_NAMES[lang] ?? lang.toUpperCase()}</span>
                <span className="tabular-nums">
                  {pct(n / total)} <span className="muted">({n})</span>
                </span>
              </li>
            ))}
        </ul>
      )}
    </section>
  )
}
