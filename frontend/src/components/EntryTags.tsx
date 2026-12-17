import { useState, type FormEvent } from 'react'
import { api, ApiError, type Tag } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

const KINDS = ['topic', 'person', 'mood', 'place', 'language', 'time'] as const

/** Tag chips on an entry: suggested ones can be confirmed or dismissed, I can add my own.
 *  People are tagged by role ("sister"), never by name (Phase 4 spec 4). */
export function EntryTags({ entryId, tags, onChange }: { entryId: number; tags: Tag[]; onChange: (t: Tag[]) => void }) {
  const { t } = useApp()
  const [adding, setAdding] = useState(false)
  const [kind, setKind] = useState<(typeof KINDS)[number]>('topic')
  const [value, setValue] = useState('')
  const [error, setError] = useState('')
  const shown = tags.filter((x) => x.kind !== 'sensitivity')

  async function act(tag: Tag, action: 'confirm' | 'dismiss') {
    const r = await api.post<{ tags: Tag[] }>(`/api/tags/${tag.id}/${action}`)
    onChange(r.tags)
  }

  async function add(e: FormEvent) {
    e.preventDefault()
    if (!value.trim()) return
    try {
      const r = await api.post<{ tags: Tag[] }>(`/api/entries/${entryId}/tags`, { kind, value: value.trim() })
      onChange(r.tags)
      setValue('')
      setAdding(false)
      setError('')
    } catch (err) {
      setError(err instanceof ApiError && err.status === 422 ? t('tags.roleNotName') : String(err))
    }
  }

  return (
    <div className="mt-2 flex flex-wrap items-center gap-1 text-xs" aria-label={t('tags.label')}>
      {shown.map((x) => (
        <span
          key={x.id}
          className={`chip ${x.status === 'suggested' ? 'border-dashed opacity-80' : ''}`}
          title={t(`tags.kind.${x.kind}` as Key)}
        >
          {x.value}
          {x.status === 'suggested' && (
            <button className="ml-1" aria-label={t('tags.confirm', { tag: x.value })} onClick={() => act(x, 'confirm')}>
              ✓
            </button>
          )}
          <button className="ml-1" aria-label={t('tags.dismiss', { tag: x.value })} onClick={() => act(x, 'dismiss')}>
            ✕
          </button>
        </span>
      ))}
      {adding ? (
        <form className="flex flex-wrap items-center gap-1" onSubmit={add}>
          <select
            className="input !w-auto !py-0 text-xs"
            aria-label={t('tags.kindLabel')}
            value={kind}
            onChange={(e) => setKind(e.target.value as (typeof KINDS)[number])}
          >
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {t(`tags.kind.${k}` as Key)}
              </option>
            ))}
          </select>
          <input
            className="input !w-32 !py-0 text-xs"
            aria-label={t('tags.value')}
            placeholder={kind === 'person' ? t('tags.rolePlaceholder') : ''}
            value={value}
            maxLength={60}
            onChange={(e) => setValue(e.target.value)}
            autoFocus
          />
          <button className="btn !py-0 text-xs" type="submit">
            {t('tags.add')}
          </button>
          <button className="underline" type="button" onClick={() => setAdding(false)}>
            {t('memory.cancel')}
          </button>
          {error && (
            <span role="alert" className="text-danger-text">
              {error}
            </span>
          )}
        </form>
      ) : (
        <button className="underline muted" onClick={() => setAdding(true)}>
          + {t('tags.addShort')}
        </button>
      )}
    </div>
  )
}
