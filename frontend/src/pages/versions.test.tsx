import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import { Versions, type Snapshot } from './DatasetVersions'

const snap: Snapshot = {
  id: 3,
  version: 'ds-2026-12-15-v1',
  created_at: '2026-12-15T10:00:00+00:00',
  manifest: {
    version: 'ds-2026-12-15-v1',
    created_at: '2026-12-15T10:00:00+00:00',
    files: { 'train.jsonl': 37, 'eval.jsonl': 4 },
    counts: {
      approved_examples: 40,
      train_examples: 36,
      eval_examples: 4,
      edited: 1,
      by_type: { opinion: 40 },
      by_topic: { work: 30, family: 10 },
      by_language: { en: 40 },
      by_source: { entry: 40 },
    },
    generator_mix: { local: 40 },
    date_range: { from: '2026-12-01', to: '2026-12-15' },
    sha256: 'abcdef0123456789abcdef',
    note: 'Alex Beispiel test set',
  },
}

function mockApi() {
  const calls: [string, string, Record<string, unknown> | null][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body ? JSON.parse(String(init.body)) : null
      calls.push([method, url, body])
      let out: unknown = { initialized: true, unlocked: false }
      if (url === '/api/dataset/snapshots' && method === 'GET') out = [snap]
      else if (url === '/api/dataset/snapshots') out = snap
      else if (url.endsWith('/export'))
        out = {
          version: snap.version,
          encrypted: body.encrypted,
          path: body.encrypted ? '/home/alex/.memory-engine/exports/x.meexport' : '/home/alex/.memory-engine/exports/x',
        }
      return new Response(JSON.stringify(out), { status: 200 })
    }),
  )
  return calls
}

const renderIt = () =>
  render(
    <AppProvider>
      <Versions />
    </AppProvider>,
  )

describe('dataset versions and export', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('lists frozen versions with their manifest summary and freezes a new one', async () => {
    const calls = mockApi()
    renderIt()
    expect(await screen.findByText('ds-2026-12-15-v1')).toBeTruthy()
    expect(screen.getByText(/36 training examples, 4 held out/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Note for this version'), { target: { value: 'after interview' } })
    fireEvent.click(screen.getByRole('button', { name: 'Freeze now' }))
    await screen.findByText('Saved as ds-2026-12-15-v1.')
    expect(calls).toContainEqual(['POST', '/api/dataset/snapshots', { note: 'after interview' }])
  })

  it('exports encrypted by default and needs a confirmation for plain files', async () => {
    const calls = mockApi()
    renderIt()
    fireEvent.click(await screen.findByRole('button', { name: 'Export' }))
    const dialog = screen.getByRole('dialog')
    const submit = () => screen.getAllByRole('button', { name: 'Export' }).at(-1) as HTMLButtonElement
    expect((screen.getByLabelText('Encrypted archive (recommended)') as HTMLInputElement).checked).toBe(true)
    expect(submit().disabled).toBe(true) // needs the passphrase

    fireEvent.click(screen.getByLabelText('Plain files'))
    expect(dialog.textContent).toContain('This file contains your personal data. Keep it safe.')
    expect(submit().disabled).toBe(true) // needs the confirm box
    fireEvent.click(screen.getByLabelText('I understand. Write the plain files.'))
    expect(submit().disabled).toBe(false)

    fireEvent.click(screen.getByLabelText('Encrypted archive (recommended)'))
    fireEvent.change(screen.getByLabelText(/Your passphrase/), { target: { value: 'correct horse' } })
    fireEvent.click(submit())
    await screen.findByText('Encrypted export written.')
    await waitFor(() =>
      expect(calls).toContainEqual([
        'POST',
        '/api/dataset/snapshots/3/export',
        { encrypted: true, passphrase: 'correct horse', confirm_plain: false },
      ]),
    )
    expect(screen.getByText(/x\.meexport/)).toBeTruthy()
  })
})
