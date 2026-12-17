import { useEffect, useMemo, useState } from 'react'
import { Button, useConfirm, useToast } from '../components/ui'
import { api, ApiError } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key } from '../lib/i18n'

type Suggestion = {
  id: string
  file_id: number
  doc_type: string
  group: string
  root: string
  from: string
  to: string
  moves: boolean
  renames: boolean
}
type LastRun = { run_id: number; created_at: string; files: number } | null
type View = { suggestions: Suggestion[]; last_run: LastRun }
type Applied = { run_id: number | null; done: number; skipped: { id: string; from: string; reason: string }[] }
type Undone = { restored: number; skipped: { file: string; reason: string }[] }

/** Phase 6 step 6: tidy watched folders. Preview, pick, apply, undo. Never deletes or overwrites. */
export function OrganizeSettings() {
  const { t } = useApp()
  const confirm = useConfirm()
  const toast = useToast()
  const [view, setView] = useState<View | null>(null)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)

  const load = () =>
    api.get<View>('/api/files/organize').then((v) => {
      setView(v)
      setPicked(new Set(v.suggestions.map((s) => s.id)))
    })
  useEffect(() => {
    void load()
  }, [])

  const groups = useMemo(() => {
    const m = new Map<string, Suggestion[]>()
    for (const s of view?.suggestions ?? [])
      m.set(`${s.root}|${s.group}`, [...(m.get(`${s.root}|${s.group}`) ?? []), s])
    return [...m.entries()]
  }, [view])

  const undo = async () => {
    setBusy(true)
    try {
      const r = await api.post<Undone>('/api/files/organize/undo')
      toast(t('organize.undone', { n: r.restored }))
      if (r.skipped.length) toast(t('organize.undoSkipped', { n: r.skipped.length }), { tone: 'error' })
      await load()
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), { tone: 'error' })
    } finally {
      setBusy(false)
    }
  }

  const applyPicked = async () => {
    const ids = [...picked]
    const ok = await confirm({
      title: t('organize.confirmTitle', { n: ids.length }),
      body: t('organize.confirmBody'),
      confirmLabel: t('organize.apply', { n: ids.length }),
    })
    if (!ok) return
    setBusy(true)
    try {
      const r = await api.post<Applied>('/api/files/organize/apply', { ids })
      if (r.done)
        toast(t('organize.done', { n: r.done }), { action: { label: t('organize.undo'), run: () => void undo() } })
      if (r.skipped.length) toast(t('organize.skipped', { n: r.skipped.length }), { tone: 'error' })
      await load()
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), { tone: 'error' })
      await load()
    } finally {
      setBusy(false)
    }
  }

  const toggle = (ids: string[], on: boolean) =>
    setPicked((p) => {
      const n = new Set(p)
      for (const id of ids) {
        if (on) n.add(id)
        else n.delete(id)
      }
      return n
    })

  if (!view) return <p className="text-sm muted">{t('common.loading')}</p>
  return (
    <div className="space-y-3 text-sm">
      <p className="muted">{t('organize.intro')}</p>
      {view.last_run && (
        <div className="flex flex-wrap items-center gap-2 rounded-md bg-[var(--color-raised)] px-3 py-2">
          <span className="mr-auto">{t('organize.lastRun', { n: view.last_run.files })}</span>
          <Button size="sm" busy={busy} onClick={undo}>
            ↩ {t('organize.undoLast')}
          </Button>
        </div>
      )}
      {groups.length === 0 ? (
        <p>{t('organize.nothing')}</p>
      ) : (
        <>
          <ul className="space-y-2">
            {groups.map(([key, list]) => {
              const ids = list.map((s) => s.id)
              const on = ids.filter((id) => picked.has(id)).length
              const g = list[0]
              const what = t(`organize.type.${g.doc_type}` as Key)
              const label =
                g.group === 'rename'
                  ? t('organize.groupRename', { n: list.length })
                  : t('organize.groupMove', { n: list.length, what, to: g.group })
              return (
                <li key={key} className="rounded-md border border-[var(--color-line)] p-2">
                  <label className="flex items-start gap-2 font-medium">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={on === ids.length}
                      ref={(el) => {
                        if (el) el.indeterminate = on > 0 && on < ids.length
                      }}
                      onChange={(e) => toggle(ids, e.target.checked)}
                    />
                    <span className="break-words">{label}</span>
                  </label>
                  <details className="mt-1 pl-6">
                    <summary className="cursor-pointer muted">{t('organize.preview', { n: list.length })}</summary>
                    <ul className="mt-1 space-y-1">
                      {list.map((s) => (
                        <li key={s.id}>
                          <label className="flex items-start gap-2">
                            <input
                              type="checkbox"
                              className="mt-1"
                              checked={picked.has(s.id)}
                              onChange={(e) => toggle([s.id], e.target.checked)}
                            />
                            <span className="min-w-0 break-all font-mono text-xs leading-5">
                              {s.from}
                              <span aria-hidden> → </span>
                              <span className="sr-only"> {t('organize.becomes')} </span>
                              {s.to}
                            </span>
                          </label>
                        </li>
                      ))}
                    </ul>
                  </details>
                </li>
              )
            })}
          </ul>
          <Button busy={busy} disabled={picked.size === 0} onClick={applyPicked}>
            {t('organize.apply', { n: picked.size })}
          </Button>
        </>
      )}
    </div>
  )
}
