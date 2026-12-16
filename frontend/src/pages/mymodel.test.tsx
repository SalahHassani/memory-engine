import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { Catalogue, Readiness } from '../lib/models'
import { MyModel } from './MyModel'

const readiness = (over: Partial<Readiness> = {}): Readiness => ({
  verdict: { level: 'amber', text: 'Ready for a trial, better at 1,000.', key: 'trial', days: null },
  checks: [
    { id: 'size', status: 'amber', text: 'x', key: 'size.amber', n: 420 },
    { id: 'eval', status: 'green', text: 'x', key: 'eval.green', n: 55 },
    { id: 'languages', status: 'amber', text: 'x', key: 'languages.amber', weak: ['fr'] },
    { id: 'claude', status: 'amber', text: 'x', key: 'claude.amber', excluded: 61 },
  ],
  counts: {
    train: 420,
    eval: 55,
    excluded_claude: 61,
    by_type: { opinion: 300, story: 175 },
    by_topic: { work: 200, family: 275 },
    by_language: { en: 300, de: 175 },
  },
  pace_per_day: 4.2,
  thresholds: { trial: 300, recommended: 1000, eval: 50 },
  estimate: {
    train_tokens: 100000,
    local_gpu: { minutes: 20, cost_eur: 0 },
    rented_gpu: { minutes: 30, cost_eur: 0.5 },
    cpu_trial: { minutes: [15, 40], cost_eur: 0, note: '' },
  },
  include_claude: false,
  terms_note: '',
  ...over,
})

const model = (id: string, name: string, over: object = {}) => ({
  id,
  name,
  hf_repo: 'x/' + id,
  params_b: 8,
  license: 'Apache-2.0',
  license_url: 'https://www.apache.org/licenses/LICENSE-2.0',
  license_note: 'Apache 2.0. Free to use.',
  gated: false,
  languages: ['en', 'de'],
  vram_train_gb: 12,
  ram_run_gb: 6.5,
  can_run: true,
  can_train_local: false,
  can_cpu_trial: false,
  run_reason: '',
  train_reason: 'No NVIDIA GPU found. Use a rented GPU.',
  estimate: { local_gpu: { minutes: 20 }, rented_gpu: { minutes: 30, cost_eur: 0.5 } },
  ...over,
})

const catalogue: Catalogue = {
  hardware: { gpus: [], ram_gb: 16, cpus: 8, best_vram_gb: 0 },
  default: 'qwen3-8b',
  recommended: 'qwen3-8b',
  models: [
    model('qwen3-8b', 'Qwen3 8B'),
    model('llama3.1-8b', 'Llama 3.1 8B Instruct', {
      gated: true,
      license: 'Llama 3.1 Community License',
      license_note: 'Llama note',
    }),
  ],
}

function mockApi(r: Readiness) {
  const calls: [string, string, unknown][] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      calls.push([method, url, init?.body ? JSON.parse(String(init.body)) : null])
      const out =
        url === '/api/models/readiness'
          ? r
          : url === '/api/models/catalogue'
            ? catalogue
            : { initialized: true, unlocked: false }
      return new Response(JSON.stringify(out), { status: 200 })
    }),
  )
  return calls
}

describe('My Model readiness', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows the honest verdict, the checks and the estimate', async () => {
    mockApi(readiness())
    render(
      <AppProvider>
        <MyModel />
      </AppProvider>,
    )
    expect((await screen.findByTestId('verdict')).textContent).toBe('Ready for a trial, better at 1,000.')
    expect(screen.getByText('420 approved training examples: enough for a trial, better at 1,000.')).toBeTruthy()
    expect(screen.getByText('Fewer than 50 examples in fr: the model will be weak there.')).toBeTruthy()
    expect(screen.getByText(/61 Claude-written example\(s\) left out/)).toBeTruthy()
    expect(screen.getByText('~€0.50')).toBeTruthy()
  })

  it('says how many days are left and toggles the Claude-example setting', async () => {
    const calls = mockApi(readiness({ verdict: { level: 'red', text: 'x', key: 'days', days: 12 } }))
    render(
      <AppProvider>
        <MyModel />
      </AppProvider>,
    )
    expect((await screen.findByTestId('verdict')).textContent).toBe('Not yet: about 12 more days at your current pace.')
    const box = screen.getByLabelText(/Also train on examples written by Claude/) as HTMLInputElement
    expect(box.checked).toBe(false)
    fireEvent.click(box)
    await waitFor(() =>
      expect(calls).toContainEqual(['PATCH', '/api/settings', { train_include_claude_examples: true }]),
    )
  })

  it('marks what this computer can run and train and shows the license of the chosen model', async () => {
    mockApi(readiness())
    render(
      <AppProvider>
        <MyModel />
      </AppProvider>,
    )
    expect(await screen.findByText(/This computer: no NVIDIA GPU, 16 GB RAM/)).toBeTruthy()
    const qwen = screen.getByRole('radio', { name: /Qwen3 8B/ }) as HTMLInputElement
    await waitFor(() => expect(qwen.checked).toBe(true)) // recommended is preselected
    expect(screen.getByText(/Apache 2.0. Free to use./)).toBeTruthy()
    fireEvent.click(screen.getByRole('radio', { name: /Llama 3.1/ }))
    expect(screen.getByText(/Llama note/)).toBeTruthy()
    expect(screen.getByText(/needs your own Hugging Face access/)).toBeTruthy()
  })
})
