import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { EmptyState, Tabs, useConfirm } from '../components/ui'
import { api, type GeneratorStatus, type SettingsView } from '../lib/api'
import { useApp } from '../lib/app'
import type { Key, Lang } from '../lib/i18n'
import { getTheme, setTheme, type Theme } from '../lib/theme'
import { Avatar } from '../components/Avatar/Avatar'
import { CostDashboard } from '../components/CostDashboard'
import { BackupLine, ChangePassphrase, RecoverySettings } from './SettingsSecurity'
import { FoldersSettings } from './SettingsFolders'
import { OrganizeSettings } from './SettingsOrganize'
import { GuardAlerts } from '../components/GuardAlerts'
import { ReminderSettings } from '../components/ReminderSettings'
import { PhoneSync } from '../components/PhoneSync'
import { useHasLocalVoice } from '../lib/tts'
import { GROUPS, groupFromHash, SettingsFilter, sectionVisible, useSettingsFilter, type Group } from './settingsFilter'

type LogRow = {
  id: number
  timestamp: string
  task: string
  model: string
  status: string
  input_tokens: number
  output_tokens: number
  cost_eur: number
  redaction_counts: Record<string, number>
  redacted_payload: { system: string; messages: { role: string; content: string }[] }
  response_text: string | null
}
type Audit = {
  id: number
  timestamp: string
  actor: string
  action: string
  target: string | null
  details: string | null
}

type VoiceStatus = { voices: Record<string, { voice: string; available: boolean }> }

function VoiceEngine({
  engine,
  onChange,
}: {
  engine: 'piper' | 'browser'
  onChange: (e: 'piper' | 'browser') => void
}) {
  const { t } = useApp()
  const [st, setSt] = useState<VoiceStatus | null>(null)
  useEffect(() => {
    api
      .get<VoiceStatus>('/api/tts/status')
      .then(setSt)
      .catch(() => {})
  }, [])
  return (
    <fieldset className="col-span-full space-y-1 text-sm">
      <legend>{t('settings.voiceEngine')}</legend>
      {(['piper', 'browser'] as const).map((e) => (
        <label key={e} className="flex items-center gap-2">
          <input type="radio" name="tts-engine" checked={engine === e} onChange={() => onChange(e)} />
          {t(e === 'piper' ? 'settings.voicePiper' : 'settings.voiceBrowser')}
        </label>
      ))}
      {engine === 'piper' && st?.voices && (
        <ul className="muted">
          {Object.entries(st.voices).map(([lang, v]) => (
            <li key={lang}>
              {lang}: {v.voice} {v.available ? '✓' : `– ${t('settings.voiceMissing')}`}
            </li>
          ))}
        </ul>
      )}
    </fieldset>
  )
}

const SEARCHABLE: [Key, Group, string][] = [
  ['settings.apiKey', 'ai', 'anthropic claude api key schlüssel'],
  ['settings.spending', 'ai', 'cost limit cap money budget kosten limit'],
  ['costs.title', 'ai', 'cost money tokens kosten geld'],
  ['settings.offline', 'privacy', 'offline internet network netzwerk'],
  ['organize.title', 'files', 'organize tidy move rename undo ordnen aufräumen verschieben umbenennen'],
  ['folders.title', 'files', 'folders documents index files ordner dokumente dateien'],
  ['guard.title', 'privacy', 'guard security ransomware ssh alerts wächter sicherheit'],
  ['routing.title', 'ai', 'model local ollama claude routing modell lokal batch battery akku'],
  ['photo.add', 'files', 'photo picture camera vision foto bild'],
  ['settings.futureMe', 'ai', 'future me mode zukunft'],
  ['phone.title', 'files', 'phone syncthing mobile handy telefon'],
  ['reminders.title', 'files', 'reminders notifications erinnerungen benachrichtigungen'],
  ['settings.passphrase', 'privacy', 'passphrase password change passwort ändern'],
  ['recovery.title', 'privacy', 'recovery code kit wiederherstellung'],
  ['settings.redaction', 'privacy', 'redaction names hide schwärzen'],
  ['settings.language', 'look', 'language theme dark light text size sprache dunkel hell'],
  ['settings.avatar', 'look', 'avatar color shape voice farbe form stimme'],
  ['settings.sent', 'privacy', 'sent ai requests log gesendet'],
  ['settings.audit', 'privacy', 'audit log history protokoll'],
  ['settings.backup', 'data', 'backup export import restore sicherung'],
  ['settings.danger', 'data', 'delete wipe everything löschen alles'],
  ['settings.exampleGen', 'ai', 'examples dataset generator ollama beispiele'],
]

function Section({
  title,
  group,
  keywords = '',
  children,
}: {
  title: string
  group: Group
  /** Extra words people may search for (English and German). */
  keywords?: string
  children: ReactNode
}) {
  const filter = useSettingsFilter()
  if (!sectionVisible(filter, group, `${title} ${keywords}`)) return null
  return (
    <section className="card space-y-3">
      <h2 className="font-semibold">{title}</h2>
      {children}
    </section>
  )
}

export function SettingsPage() {
  const { t, setSettings, setHasApiKey, setLang, refresh } = useApp()
  const askConfirm = useConfirm()
  const [group, setGroup] = useState<Group>(() => groupFromHash(window.location.hash))
  useEffect(() => {
    const onHash = () => setGroup(groupFromHash(window.location.hash))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  const [query, setQuery] = useState('')
  const [s, setS] = useState<SettingsView | null>(null)
  const [theme, setThemeState] = useState<Theme>(getTheme)
  const [key, setKey] = useState('')
  const [msg, setMsg] = useState('')
  const [log, setLog] = useState<LogRow[] | null>(null)
  const [audit, setAudit] = useState<Audit[] | null>(null)
  const [openLog, setOpenLog] = useState<number | null>(null)
  const [exportPass, setExportPass] = useState('')
  const [importPass, setImportPass] = useState('')
  const [importFile, setImportFile] = useState<File | null>(null)
  const [confirm, setConfirm] = useState('')
  const [backups, setBackups] = useState(0)

  useEffect(() => {
    api.get<SettingsView>('/api/settings').then(setS)
  }, [])
  if (!s) return <p className="muted">{t('common.loading')}</p>

  const flash = (m: string) => {
    setMsg(m)
    window.setTimeout(() => setMsg(''), 2500)
  }
  async function patch(changes: Partial<SettingsView>) {
    try {
      const next = await api.patch<SettingsView>('/api/settings', changes as Record<string, unknown>)
      setS(next)
      setSettings(next)
      if (changes.language) setLang(changes.language as Lang)
      flash(t('settings.saved'))
    } catch (e) {
      flash((e as Error).message)
    }
  }

  async function saveKey(e: FormEvent) {
    e.preventDefault()
    try {
      await api.put('/api/settings/api-key', { api_key: key })
      setKey('')
      setHasApiKey(true)
      setS({ ...s!, has_api_key: true })
      flash(t('settings.saved'))
    } catch (err) {
      flash((err as Error).message)
    }
  }

  async function doExport(e: FormEvent) {
    e.preventDefault()
    try {
      const blob = await api.blob('/api/settings/export', 'POST', { passphrase: exportPass })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `memory-engine-${new Date().toISOString().slice(0, 10)}.mebackup`
      a.click()
      URL.revokeObjectURL(a.href)
      setExportPass('')
      setBackups((n) => n + 1)
    } catch (err) {
      flash((err as Error).message)
    }
  }

  async function doImport(e: FormEvent) {
    e.preventDefault()
    if (!importFile) return
    if (
      !(await askConfirm({
        title: t('settings.import'),
        body: t('settings.importWarn'),
        confirmLabel: t('settings.importConfirm'),
      }))
    )
      return
    const fd = new FormData()
    fd.append('passphrase', importPass)
    fd.append('file', importFile)
    try {
      await api.post('/api/settings/import', fd)
      await refresh()
    } catch (err) {
      flash((err as Error).message)
    }
  }

  async function deleteAll(e: FormEvent) {
    e.preventDefault()
    try {
      await api.post('/api/settings/delete-everything', { confirm })
      await refresh()
    } catch (err) {
      flash((err as Error).message)
    }
  }

  const av = s.avatar
  return (
    <SettingsFilter.Provider value={{ group, query }}>
      <div className="space-y-4">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-semibold">{t('settings.title')}</h1>
          {msg && (
            <span role="status" className="chip">
              {msg}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-0 max-w-full">
            <Tabs
              label={t('settings.groups')}
              value={group}
              onChange={(g) => {
                setGroup(g)
                setQuery('')
              }}
              tabs={GROUPS.map((g) => ({ value: g, label: t(`settings.group.${g}` as Key) }))}
            />
          </div>
          <label className="ml-auto flex min-w-[14rem] flex-1 flex-col gap-1 text-sm font-medium sm:max-w-xs">
            {t('settings.search')}
            <input
              type="search"
              className="input"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t('settings.searchHint')}
            />
          </label>
        </div>
        {query && !SEARCHABLE.some(([key, g, kw]) => sectionVisible({ group: null, query }, g, `${t(key)} ${kw}`)) && (
          <EmptyState icon="🔍" title={t('settings.noMatch')} />
        )}

        <Section title={t('settings.apiKey')} group="ai" keywords="anthropic claude api key schlüssel">
          <p className="text-sm muted">{s.has_api_key ? t('settings.keySet') : t('settings.keyMissing')}</p>
          <form onSubmit={saveKey} className="flex gap-2">
            <input
              className="input"
              type="password"
              autoComplete="off"
              placeholder="sk-ant-…"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              aria-label={t('settings.apiKey')}
            />
            <button className="btn" disabled={key.length < 10}>
              {t('settings.saveKey')}
            </button>
            {s.has_api_key && (
              <button
                type="button"
                className="btn"
                onClick={async () => {
                  await api.del('/api/settings/api-key')
                  setHasApiKey(false)
                  setS({ ...s, has_api_key: false })
                }}
              >
                {t('settings.removeKey')}
              </button>
            )}
          </form>
          <p className="text-xs muted">
            {t('settings.models')}:{' '}
            {Object.entries(s.models)
              .map(([k, v]) => `${k} = ${v}`)
              .join(' · ')}
          </p>
          {!s.semantic_search && <p className="text-xs text-warn-text">{t('settings.semanticOff')}</p>}
          {!s.transcription_available && <p className="text-xs text-warn-text">{t('settings.transcriptionOff')}</p>}
        </Section>

        <Section title={t('settings.spending')} group="ai" keywords="cost limit cap money budget kosten limit">
          <div className="flex items-center gap-3">
            <input
              className="input !w-32"
              type="number"
              min={0}
              max={100}
              step={0.1}
              defaultValue={s.spending_cap_eur}
              onBlur={(e) => patch({ spending_cap_eur: Number(e.target.value) })}
              aria-label={t('settings.spending')}
            />
            <span className="text-sm muted">
              {t('settings.spentToday')}: €{s.spent_today_eur.toFixed(3)}
            </span>
          </div>
        </Section>

        <Section title={t('costs.title')} group="ai" keywords="cost money tokens kosten geld">
          <CostDashboard />
        </Section>

        <Section title={t('settings.offline')} group="privacy" keywords="offline internet network netzwerk">
          <label className="flex gap-2 items-start text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={s.offline_fallback}
              onChange={(e) => patch({ offline_fallback: e.target.checked })}
            />
            {t('settings.offlineText')}
          </label>
        </Section>

        <Section
          title={t('folders.title')}
          group="files"
          keywords="folders documents index files ordner dokumente dateien"
        >
          <FoldersSettings />
        </Section>

        <Section
          title={t('organize.title')}
          group="files"
          keywords="organize tidy move rename undo ordnen aufräumen verschieben umbenennen"
        >
          <OrganizeSettings />
        </Section>

        <Section
          title={t('guard.title')}
          group="privacy"
          keywords="guard security ransomware ssh alerts wächter sicherheit"
        >
          <GuardAlerts mode="settings" />
        </Section>

        <Section
          title={t('routing.title')}
          group="ai"
          keywords="model local ollama claude routing modell lokal batch battery akku"
        >
          <p className="text-sm muted mb-2">{t('routing.text')}</p>
          {(['chat', 'extract_facts', 'documents', 'weekly_summary'] as const).map((task) => (
            <label key={task} className="flex items-center justify-between gap-2 text-sm py-1">
              <span>{t(`routing.task.${task}`)}</span>
              <select
                aria-label={t(`routing.task.${task}`)}
                value={s.model_routing?.[task] ?? 'auto'}
                onChange={(e) =>
                  patch({
                    model_routing: { [task]: e.target.value } as SettingsView['model_routing'],
                  })
                }
              >
                {(['claude', 'local', 'auto'] as const).map((c) => (
                  <option key={c} value={c}>
                    {t(`routing.choice.${c}`)}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <label className="flex items-center justify-between gap-2 text-sm py-1">
            <span>{t('routing.idle')}</span>
            <input
              type="number"
              min={0}
              max={1440}
              className="w-20"
              aria-label={t('routing.idle')}
              value={s.model_idle_minutes ?? 5}
              onChange={(e) => patch({ model_idle_minutes: Math.max(0, Number(e.target.value) || 0) })}
            />
          </label>
          <label className="flex gap-2 items-start text-sm py-1">
            <input
              type="checkbox"
              className="mt-1"
              checked={s.use_batch_api ?? true}
              onChange={(e) => patch({ use_batch_api: e.target.checked })}
            />
            <span>
              {t('routing.batch')}
              <span className="block text-xs muted">{t('routing.batchHint')}</span>
            </span>
          </label>
          <label className="flex gap-2 items-start text-sm py-1">
            <input
              type="checkbox"
              className="mt-1"
              checked={s.battery_saver ?? true}
              onChange={(e) => patch({ battery_saver: e.target.checked })}
            />
            <span>
              {t('routing.battery')}
              <span className="block text-xs muted">{t('routing.batteryHint')}</span>
            </span>
          </label>
        </Section>

        <Section title={t('photo.add')} group="files" keywords="photo picture camera vision foto bild">
          <label className="flex gap-2 items-start text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={!!s.photo_keep_location}
              onChange={(e) => patch({ photo_keep_location: e.target.checked })}
            />
            <span>
              {t('photo.locationLabel')}
              <span className="block text-xs muted">{t('photo.locationHint')}</span>
            </span>
          </label>
          <label className="block text-sm">
            {t('photo.visionModel')}
            <input
              className="input mt-1"
              defaultValue={s.vision_model ?? 'qwen3-vl:4b'}
              onBlur={(e) => e.target.value.trim() && patch({ vision_model: e.target.value.trim() })}
            />
            <span className="block text-xs muted">ollama pull {s.vision_model ?? 'qwen3-vl:4b'}</span>
          </label>
        </Section>

        <Section title={t('settings.futureMe')} group="ai" keywords="future me mode zukunft">
          <div className="grid gap-3 sm:grid-cols-2 text-sm">
            <label>
              {t('settings.futureYears')}
              <input
                className="input mt-1"
                type="number"
                min={1}
                max={30}
                defaultValue={s.future_years}
                onBlur={(e) => patch({ future_years: Math.max(1, Math.min(30, Number(e.target.value) || 10)) })}
              />
            </label>
            <label className="flex gap-2 items-start sm:col-span-2">
              <input
                type="checkbox"
                className="mt-1"
                checked={s.healthy_use}
                onChange={(e) => patch({ healthy_use: e.target.checked })}
              />
              {t('settings.healthyUse')}
            </label>
            {s.healthy_use && (
              <label>
                {t('settings.healthyUseAfter')}
                <input
                  className="input mt-1"
                  type="number"
                  min={5}
                  max={1000}
                  defaultValue={s.healthy_use_daily_messages}
                  onBlur={(e) =>
                    patch({ healthy_use_daily_messages: Math.max(5, Math.min(1000, Number(e.target.value) || 40)) })
                  }
                />
              </label>
            )}
          </div>
        </Section>

        <Section title={t('phone.title')} group="files" keywords="phone syncthing mobile handy telefon">
          <PhoneSync />
        </Section>

        <Section
          title={t('reminders.title')}
          group="files"
          keywords="reminders notifications erinnerungen benachrichtigungen"
        >
          <ReminderSettings />
        </Section>

        <Section title={t('settings.passphrase')} group="privacy" keywords="passphrase password change passwort ändern">
          <ChangePassphrase />
        </Section>

        <Section title={t('recovery.title')} group="privacy" keywords="recovery code kit wiederherstellung">
          <RecoverySettings />
        </Section>

        <Section title={t('settings.redaction')} group="privacy" keywords="redaction names hide schwärzen">
          <div className="flex flex-wrap gap-3">
            {s.redaction_categories.map((c) => (
              <label key={c} className="flex items-center gap-1 text-sm">
                <input
                  type="checkbox"
                  checked={s.redaction_allowed.includes(c)}
                  onChange={(e) =>
                    patch({
                      redaction_allowed: e.target.checked
                        ? [...s.redaction_allowed, c]
                        : s.redaction_allowed.filter((x) => x !== c),
                    })
                  }
                />
                {t(`redact.${c}` as Key)}
              </label>
            ))}
          </div>
        </Section>

        <Section
          title={t('settings.language')}
          group="look"
          keywords="language theme dark light text size sprache dunkel hell"
        >
          <div className="grid sm:grid-cols-2 gap-3 text-sm">
            <label>
              {t('settings.language')}
              <select
                className="input mt-1"
                value={s.language}
                onChange={(e) => patch({ language: e.target.value as Lang })}
              >
                <option value="en">English</option>
                <option value="de">Deutsch</option>
              </select>
            </label>
            <label>
              {t('settings.theme')}
              <select
                className="input mt-1"
                value={theme}
                onChange={(e) => {
                  setTheme(e.target.value as Theme)
                  setThemeState(e.target.value as Theme)
                }}
              >
                {(['system', 'light', 'dark'] as const).map((x) => (
                  <option key={x} value={x}>
                    {t(`theme.${x}` as Key)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t('settings.autolock')}
              <input
                className="input mt-1"
                type="number"
                min={1}
                max={1440}
                defaultValue={s.autolock_minutes}
                onBlur={(e) => patch({ autolock_minutes: Number(e.target.value) })}
              />
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={s.voice_replies}
                onChange={(e) => patch({ voice_replies: e.target.checked })}
              />{' '}
              {t('settings.voice')}
            </label>
            {s.voice_replies && (
              <VoiceEngine engine={s.tts_engine ?? 'piper'} onChange={(e) => patch({ tts_engine: e })} />
            )}
            {s.voice_replies && <LocalVoiceNote lang={s.language as Lang} />}
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={s.large_text} onChange={(e) => patch({ large_text: e.target.checked })} />{' '}
              {t('settings.largeText')}
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={s.extract_on_save}
                onChange={(e) => patch({ extract_on_save: e.target.checked })}
              />{' '}
              {t('settings.extractOnSave')}
            </label>
          </div>
        </Section>

        <Section title={t('settings.avatar')} group="look" keywords="avatar color shape voice farbe form stimme">
          <div className="flex flex-wrap items-center gap-6">
            <Avatar state="happy" color={av.color} accent={av.accent} shape={av.shape} size={120} name={av.name} />
            <div className="grid gap-2 text-sm">
              <label>
                {t('settings.avatarName')}{' '}
                <input
                  className="input !w-48"
                  defaultValue={av.name}
                  maxLength={40}
                  onBlur={(e) => patch({ avatar: { ...av, name: e.target.value || 'Doppel' } })}
                />
              </label>
              <label className="flex items-center gap-2">
                {t('settings.color')}{' '}
                <input
                  type="color"
                  value={av.color}
                  onChange={(e) => patch({ avatar: { ...av, color: e.target.value } })}
                />
              </label>
              <label className="flex items-center gap-2">
                {t('settings.accent')}{' '}
                <input
                  type="color"
                  value={av.accent}
                  onChange={(e) => patch({ avatar: { ...av, accent: e.target.value } })}
                />
              </label>
              <label>
                {t('settings.shape')}{' '}
                <select
                  className="input !w-auto"
                  value={av.shape}
                  onChange={(e) => patch({ avatar: { ...av, shape: e.target.value as 'blob' } })}
                >
                  <option value="blob">{t('onb.shape.blob')}</option>
                  <option value="round">{t('onb.shape.round')}</option>
                  <option value="tall">{t('onb.shape.tall')}</option>
                </select>
              </label>
            </div>
          </div>
        </Section>

        <GeneratorSection s={s} patch={patch} />

        <Section title={t('settings.sent')} group="privacy" keywords="sent ai requests log gesendet">
          <p className="text-sm muted">{t('settings.sentIntro')}</p>
          <button
            className="btn"
            onClick={async () => setLog(log ? null : await api.get<LogRow[]>('/api/settings/ai-log'))}
          >
            {log ? t('settings.hide') : t('settings.show')}
          </button>
          {log && (
            <ul className="space-y-2 text-sm">
              {log.length === 0 && <li className="muted">–</li>}
              {log.map((r) => (
                <li key={r.id} className="border border-[var(--color-line)] rounded-xl p-2">
                  <button
                    className="w-full text-left flex flex-wrap gap-2"
                    onClick={() => setOpenLog(openLog === r.id ? null : r.id)}
                    aria-expanded={openLog === r.id}
                  >
                    <span>{new Date(r.timestamp).toLocaleString()}</span>
                    <span className="chip">{r.task}</span>
                    <span className="chip">{r.model}</span>
                    <span className="chip">{r.status}</span>
                    <span className="muted">
                      {r.input_tokens}+{r.output_tokens} tok · €{r.cost_eur.toFixed(4)}
                    </span>
                    {Object.keys(r.redaction_counts).length > 0 && (
                      <span className="chip">
                        🛡{' '}
                        {Object.entries(r.redaction_counts)
                          .map(([k, v]) => `${k}×${v}`)
                          .join(' ')}
                      </span>
                    )}
                  </button>
                  {openLog === r.id && (
                    <pre className="mt-2 text-xs whitespace-pre-wrap break-words max-h-96 overflow-auto bg-steel-950/5 rounded p-2">
                      {`SYSTEM:\n${r.redacted_payload.system}\n\n${r.redacted_payload.messages.map((m) => `${m.role.toUpperCase()}:\n${m.content}`).join('\n\n')}\n\nRESPONSE:\n${r.response_text ?? ''}`}
                    </pre>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title={t('settings.audit')} group="privacy" keywords="audit log history protokoll">
          <button
            className="btn"
            onClick={async () => setAudit(audit ? null : await api.get<Audit[]>('/api/settings/audit-log'))}
          >
            {audit ? t('settings.hide') : t('settings.show')}
          </button>
          {audit && (
            <ul className="text-xs space-y-0.5 max-h-80 overflow-auto">
              {audit.map((a) => (
                <li key={a.id}>
                  <span className="muted">{new Date(a.timestamp).toLocaleString()}</span> · {a.actor} ·{' '}
                  <strong>{a.action}</strong> {a.target} {a.details && <code>{a.details}</code>}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title={t('settings.backup')} group="data" keywords="backup export import restore sicherung">
          <BackupLine refreshKey={backups} />
          <form onSubmit={doExport} className="flex flex-wrap gap-2">
            <input
              className="input !w-64"
              type="password"
              placeholder={t('settings.passphrasePrompt')}
              value={exportPass}
              onChange={(e) => setExportPass(e.target.value)}
              aria-label={t('settings.passphrasePrompt')}
            />
            <button className="btn" disabled={!exportPass}>
              ⬇ {t('settings.export')}
            </button>
          </form>
          <form onSubmit={doImport} className="flex flex-wrap gap-2 items-center">
            <input
              type="file"
              accept=".mebackup"
              onChange={(e) => setImportFile(e.target.files?.[0] ?? null)}
              aria-label={t('settings.import')}
            />
            <input
              className="input !w-64"
              type="password"
              placeholder={t('settings.passphrasePrompt')}
              value={importPass}
              onChange={(e) => setImportPass(e.target.value)}
            />
            <button className="btn" disabled={!importFile || !importPass}>
              ⬆ {t('settings.import')}
            </button>
          </form>
          <p className="text-xs muted">
            {t('settings.importWarn')} · {s.data_dir}
          </p>
        </Section>

        <Section title={t('settings.danger')} group="data" keywords="delete wipe everything löschen alles">
          <p className="text-sm">{t('settings.dangerText')}</p>
          <form onSubmit={deleteAll} className="flex flex-wrap gap-2">
            <input
              className="input !w-64"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              placeholder="DELETE EVERYTHING"
              aria-label={t('settings.danger')}
            />
            <button className="btn btn-danger" disabled={confirm !== 'DELETE EVERYTHING'}>
              {t('settings.deleteButton')}
            </button>
          </form>
        </Section>
      </div>
    </SettingsFilter.Provider>
  )
}

export function GeneratorSection({
  s,
  patch,
}: {
  s: SettingsView
  patch: (changes: Partial<SettingsView>) => Promise<void>
}) {
  const { t } = useApp()
  const [g, setG] = useState<GeneratorStatus | null>(null)
  const [model, setModel] = useState(s.ollama_model)

  const check = () => api.get<GeneratorStatus>('/api/settings/generator').then(setG)
  useEffect(() => {
    check()
  }, [s.ollama_model, s.example_generator])

  const choose = (v: 'local' | 'claude' | 'off') => patch({ example_generator: v })
  const o = g?.ollama
  return (
    <Section title={t('settings.exampleGen')} group="ai" keywords="examples dataset generator ollama beispiele">
      <p className="text-sm muted">{t('settings.genIntro')}</p>
      <fieldset className="space-y-2">
        <legend className="sr-only">{t('settings.exampleGen')}</legend>
        <label className="flex items-start gap-2">
          <input type="radio" name="gen" checked={s.example_generator === 'local'} onChange={() => choose('local')} />
          <span>
            <strong>{t('settings.genLocal')}</strong> <span className="chip">{t('settings.recommended')}</span>
            <br />
            <span className="text-sm muted">{t('settings.genLocalHelp')}</span>
          </span>
        </label>
        <label className="flex items-start gap-2">
          <input
            type="radio"
            name="gen"
            checked={s.example_generator === 'claude'}
            disabled={!s.claude_generator_opt_in}
            onChange={() => choose('claude')}
          />
          <span>
            <strong>{t('settings.genClaude')}</strong>
            <br />
            <span className="text-sm muted">{t('settings.genClaudeHelp')}</span>
          </span>
        </label>
        <label className="flex items-start gap-2">
          <input type="radio" name="gen" checked={s.example_generator === 'off'} onChange={() => choose('off')} />
          <strong>{t('settings.genOff')}</strong>
        </label>
      </fieldset>

      <div className="text-sm rounded-xl border border-warn-300 bg-warn-50 text-warn-900 p-3 dark:bg-warn-950 dark:text-warn-100 space-y-2">
        <p role="note">{s.terms_note}</p>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={s.claude_generator_opt_in}
            onChange={(e) => patch({ claude_generator_opt_in: e.target.checked })}
          />
          {t('settings.genOptIn')}
        </label>
      </div>

      <div className="space-y-2" aria-live="polite">
        <h3 className="font-medium text-sm">{t('settings.ollama')}</h3>
        {!o ? (
          <p className="text-sm muted">{t('common.loading')}</p>
        ) : !o.running ? (
          <p className="text-sm">
            {t('settings.ollamaMissing')} <code className="break-all">{o.install_guide}</code>
          </p>
        ) : o.model_ready ? (
          <p className="text-sm">✓ {t('settings.ollamaReady', { version: o.version ?? '?', model: s.ollama_model })}</p>
        ) : (
          <p className="text-sm">
            {t('settings.ollamaNoModel')} <code>ollama pull {s.ollama_model}</code>
          </p>
        )}
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (model.trim()) patch({ ollama_model: model.trim() })
          }}
        >
          <label className="text-sm">
            {t('settings.ollamaModel')}
            <input className="input" list="ollama-models" value={model} onChange={(e) => setModel(e.target.value)} />
          </label>
          <datalist id="ollama-models">
            {[...new Set([...(o?.recommended ?? []), ...(o?.models ?? [])])].map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
          <button className="btn">{t('common.save')}</button>
          <button type="button" className="btn" onClick={check}>
            {t('settings.ollamaCheck')}
          </button>
        </form>
      </div>
    </Section>
  )
}

/** Spoken replies only use voices that run on this computer (review fix 0.1). */
function LocalVoiceNote({ lang }: { lang: Lang }) {
  const { t } = useApp()
  const has = useHasLocalVoice(lang)
  if (has) return null
  return (
    <p className="muted col-span-full text-sm" role="note">
      {t('settings.noLocalVoice')}
    </p>
  )
}
