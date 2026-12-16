import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../lib/app'
import type { GeneratorStatus, SettingsView } from '../lib/api'
import { GeneratorSection } from './Settings'

const base = {
  example_generator: 'local',
  ollama_model: 'qwen2.5:7b-instruct',
  claude_generator_opt_in: false,
  terms_note: "Anthropic's terms restrict using Claude outputs to train other AI models.",
} as unknown as SettingsView

function mockApi(ollama: Partial<GeneratorStatus['ollama']>) {
  const gen = {
    ...base,
    ollama: { running: false, version: null, models: [], model_ready: false, recommended: [], ...ollama },
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const body = url.includes('/api/settings/generator') ? gen : { initialized: true, unlocked: false }
      return new Response(JSON.stringify(body), { status: 200 })
    }),
  )
}

const renderSection = (s: SettingsView = base) =>
  render(
    <AppProvider>
      <GeneratorSection s={s} patch={async () => {}} />
    </AppProvider>,
  )

describe('generator settings', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows a one-line install guide when Ollama is missing', async () => {
    mockApi({ install_guide: 'curl -fsSL https://ollama.com/install.sh | sh' })
    renderSection()
    expect(await screen.findByText(/ollama\.com\/install\.sh/)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /Local model/ })).toBeChecked()
  })

  it('needs the opt-in before Claude can be chosen, and shows the terms note', async () => {
    mockApi({ running: true, version: '0.13.0', model_ready: true })
    renderSection()
    expect(await screen.findByText(/is ready/)).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /^Claude/ })).toBeDisabled()
    expect(screen.getByRole('note')).toHaveTextContent('train other AI models')
  })

  it('tells me to pull the model when Ollama runs without it', async () => {
    mockApi({ running: true, version: '0.13.0', model_ready: false })
    renderSection({ ...base, claude_generator_opt_in: true } as SettingsView)
    expect(await screen.findByText('ollama pull qwen2.5:7b-instruct')).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: /^Claude/ })).toBeEnabled()
  })
})
