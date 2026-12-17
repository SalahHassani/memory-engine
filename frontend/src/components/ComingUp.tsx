import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

type DocDate = { id: number; kind: string; date: string; meaning: string; name: string; days_left: number }
type View = { confirmed: DocDate[]; suggested: DocDate[] }

/** Phase 5: deadlines and expiry dates found in my documents. Suggested dates wait for my OK. */
export function ComingUp() {
  const { t } = useApp()
  const [view, setView] = useState<View>({ confirmed: [], suggested: [] })
  const load = () =>
    api
      .get<View>('/api/files/coming-up')
      .then((r) => setView({ confirmed: r?.confirmed ?? [], suggested: r?.suggested ?? [] }))
      .catch(() => {})
  useEffect(() => {
    void load()
  }, [])

  async function set(id: number, status: 'confirmed' | 'dismissed') {
    await api.patch(`/api/files/dates/${id}`, { status })
    await load()
  }

  if (!view.confirmed.length && !view.suggested.length) return null
  return (
    <section className="card w-full max-w-xl text-sm" aria-label={t('comingUp.title')}>
      <p className="font-medium">{t('comingUp.title')}</p>
      <ul className="mt-1 space-y-1">
        {view.confirmed.slice(0, 5).map((d) => (
          <li key={d.id} className={d.days_left <= 14 ? 'font-medium' : ''}>
            {t('comingUp.line', { meaning: d.meaning, name: d.name, days: String(d.days_left) })}
          </li>
        ))}
      </ul>
      {view.suggested.slice(0, 3).map((d) => (
        <div key={d.id} className="mt-2 flex flex-wrap items-center gap-2">
          <span>
            {t('comingUp.suggest', {
              kind: t(`comingUp.kind.${d.kind}` as Key),
              date: d.date,
              name: d.name,
            })}
          </span>
          <button type="button" className="underline" onClick={() => void set(d.id, 'confirmed')}>
            {t('comingUp.confirm')}
          </button>
          <button type="button" className="underline opacity-70" onClick={() => void set(d.id, 'dismissed')}>
            {t('comingUp.dismiss')}
          </button>
        </div>
      ))}
    </section>
  )
}
