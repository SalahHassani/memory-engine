import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'
import { OPEN_SEARCH } from '../lib/events'

type Hit = {
  id: string | number
  text: string
  date?: string | null
  title?: string
  by?: string
  status?: string
  path?: string
}
type Result = { query: string; groups: Partial<Record<Group, Hit[]>>; semantic?: boolean }
type Group = 'entries' | 'memories' | 'files' | 'goals' | 'decisions' | 'examples'
const ORDER: Group[] = ['entries', 'memories', 'files', 'goals', 'decisions', 'examples']
const PAGE: Record<Group, string> = {
  entries: 'journal',
  memories: 'memory',
  files: 'files',
  goals: 'goals',
  decisions: 'home',
  examples: 'dataset',
}

function goTo(page: string) {
  window.location.hash = `#/${page}`
}

/** Ctrl+K anywhere: search entries, memories, goals, decisions and examples by meaning and
 *  by word (Phase 4 spec 6). Arrow keys move, Enter opens the page, Esc closes. */
export function SearchPalette() {
  const { t } = useApp()
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [res, setRes] = useState<Result | null>(null)
  const [busy, setBusy] = useState(false)
  const [sel, setSel] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const back = useRef<HTMLElement | null>(null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        back.current = document.activeElement as HTMLElement | null
        setOpen((o) => !o)
      }
    }
    const onOpen = () => {
      back.current = document.activeElement as HTMLElement | null
      setOpen(true)
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener(OPEN_SEARCH, onOpen)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener(OPEN_SEARCH, onOpen)
    }
  }, [])

  useEffect(() => {
    if (open) input.current?.focus()
    else back.current?.focus?.()
  }, [open])

  useEffect(() => {
    if (!open || !q.trim()) return
    const timer = window.setTimeout(() => {
      setBusy(true)
      api
        .get<Result>(`/api/search/all?q=${encodeURIComponent(q)}`)
        .then((r) => {
          setRes(r)
          setSel(0)
        })
        .catch(() => setRes({ query: q, groups: {} }))
        .finally(() => setBusy(false))
    }, 200)
    return () => window.clearTimeout(timer)
  }, [q, open])

  const flat = useMemo(
    () => (res && q.trim() ? ORDER.flatMap((g) => (res.groups[g] ?? []).map((h) => ({ g, h }))) : []),
    [res, q],
  )

  if (!open) return null
  const close = () => {
    setOpen(false)
    setQ('')
    setRes(null)
  }
  const pick = (i: number) => {
    const item = flat[i]
    if (!item) return
    close()
    if (item.g === 'files') {
      // Files open in the desktop's default app (Phase 5).
      void api.post(`/api/files/${item.h.id}/open`, { reveal: false }).catch(() => undefined)
      return
    }
    goTo(PAGE[item.g])
  }

  let idx = -1
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-steel-950/40 p-4 pt-[10vh]" onClick={close}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t('search.title')}
        className="card w-full max-w-xl space-y-3 max-h-[75vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <input
          ref={input}
          className="input"
          role="combobox"
          aria-expanded={flat.length > 0}
          aria-controls="search-results"
          aria-activedescendant={flat.length ? `sr-${sel}` : undefined}
          aria-label={t('search.title')}
          placeholder={t('search.placeholder')}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') close()
            else if (e.key === 'ArrowDown') {
              e.preventDefault()
              setSel((s) => Math.min(flat.length - 1, s + 1))
            } else if (e.key === 'ArrowUp') {
              e.preventDefault()
              setSel((s) => Math.max(0, s - 1))
            } else if (e.key === 'Enter') pick(sel)
          }}
        />
        {busy && <p className="text-xs muted">{t('common.loading')}</p>}
        {res && q.trim() && !busy && flat.length === 0 && <p className="text-sm muted">{t('search.none')}</p>}
        <div id="search-results" role="listbox" aria-label={t('search.results')} className="space-y-3">
          {res &&
            q.trim() &&
            ORDER.filter((g) => res.groups[g]?.length).map((g) => (
              <div key={g} role="group" aria-label={t(`search.group.${g}` as Key)}>
                <h3 className="text-xs uppercase tracking-wide muted mb-1">{t(`search.group.${g}` as Key)}</h3>
                <ul className="space-y-1">
                  {res.groups[g]!.map((h) => {
                    idx += 1
                    const i = idx
                    return (
                      <li
                        key={`${g}-${h.id}`}
                        id={`sr-${i}`}
                        role="option"
                        aria-selected={i === sel}
                        className={`rounded-lg px-2 py-1 cursor-pointer text-sm ${i === sel ? 'bg-accent-100 dark:bg-accent-900/40' : ''}`}
                        onMouseEnter={() => setSel(i)}
                        onClick={() => pick(i)}
                      >
                        {h.title && <div className="font-medium">{h.title}</div>}
                        <div className="line-clamp-2">{h.text}</div>
                        <div className="text-xs muted">
                          {h.path && <span className="font-mono break-all">{h.path}</span>}
                          {h.date}
                          {h.by && ` · ${t(`search.by.${h.by}` as Key)}`}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
        </div>
        <p className="text-xs muted">{t('search.hint')}</p>
      </div>
    </div>
  )
}
