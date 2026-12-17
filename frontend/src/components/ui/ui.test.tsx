import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MotionGlobalConfig } from 'framer-motion'
import { useState } from 'react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { AppProvider } from '../../lib/app'
import { Button, Menu, Select, Skeleton, Tabs, TextInput, UIProvider, useConfirm, useToast } from '.'

beforeAll(() => {
  MotionGlobalConfig.skipAnimations = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify({ initialized: true, unlocked: false }))),
  )
})
afterEach(cleanup)

const wrap = (ui: React.ReactNode) =>
  render(
    <AppProvider>
      <UIProvider>{ui}</UIProvider>
    </AppProvider>,
  )

describe('Button', () => {
  it('is type=button by default and busy blocks clicks', () => {
    const onClick = vi.fn()
    render(
      <Button busy onClick={onClick}>
        Save entry
      </Button>,
    )
    const b = screen.getByRole('button', { name: 'Save entry' })
    expect(b).toHaveAttribute('type', 'button')
    expect(b).toHaveAttribute('aria-busy', 'true')
    fireEvent.click(b)
    expect(onClick).not.toHaveBeenCalled()
  })
})

describe('Field', () => {
  it('label above, hint and error are wired for screen readers', () => {
    render(<TextInput label="Your name" hint="Only you see this" error="Too long" defaultValue="" />)
    const input = screen.getByLabelText('Your name')
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(input).toHaveAccessibleDescription('Only you see this Too long')
    expect(screen.getByRole('alert')).toHaveTextContent('Too long')
  })

  it('select is a labelled native select', () => {
    render(
      <Select
        label="Language"
        options={[
          { value: 'en', label: 'English' },
          { value: 'de', label: 'Deutsch' },
        ]}
      />,
    )
    expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('en')
  })
})

describe('Skeleton', () => {
  it('announces loading', () => {
    render(<Skeleton label="Loading entries" />)
    expect(screen.getByRole('status', { name: 'Loading entries' })).toHaveAttribute('aria-busy', 'true')
  })
})

describe('Tabs', () => {
  function Demo() {
    const [v, setV] = useState<'timeline' | 'calendar' | 'list'>('timeline')
    return (
      <Tabs
        label="View"
        value={v}
        onChange={setV}
        tabs={[
          { value: 'timeline', label: 'Timeline' },
          { value: 'calendar', label: 'Calendar' },
          { value: 'list', label: 'List' },
        ]}
      />
    )
  }
  it('arrow keys move, wrap around, and only the active tab is tabbable', () => {
    render(<Demo />)
    const [a, b, c] = screen.getAllByRole('tab')
    expect(a).toHaveAttribute('aria-selected', 'true')
    expect(b).toHaveAttribute('tabindex', '-1')
    fireEvent.keyDown(a, { key: 'ArrowRight' })
    expect(b).toHaveAttribute('aria-selected', 'true')
    expect(b).toHaveFocus()
    fireEvent.keyDown(b, { key: 'End' })
    expect(c).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(c, { key: 'ArrowRight' })
    expect(a).toHaveAttribute('aria-selected', 'true')
  })
})

describe('Menu', () => {
  it('opens, arrow keys move, Escape closes and focus returns to the button', async () => {
    const onRename = vi.fn()
    render(
      <Menu
        label="Entry actions"
        button="More"
        items={[
          { label: 'Rename', onSelect: onRename },
          { label: 'Delete', onSelect: () => {}, danger: true },
        ]}
      />,
    )
    const btn = screen.getByRole('button', { name: 'More' })
    expect(btn).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(btn)
    const menu = await screen.findByRole('menu', { name: 'Entry actions' })
    const [rename, del] = screen.getAllByRole('menuitem')
    expect(rename).toHaveFocus()
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(del).toHaveFocus()
    fireEvent.keyDown(menu, { key: 'ArrowDown' })
    expect(rename).toHaveFocus()
    fireEvent.keyDown(menu, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('menu')).not.toBeInTheDocument())
    expect(btn).toHaveFocus()
    fireEvent.click(btn)
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Rename' }))
    expect(onRename).toHaveBeenCalledOnce()
  })
})

describe('Confirm dialog', () => {
  function Demo({ onResult }: { onResult: (v: boolean) => void }) {
    const confirm = useConfirm()
    return (
      <button
        onClick={async () =>
          onResult(await confirm({ title: 'Delete this entry?', confirmLabel: 'Delete entry', danger: true }))
        }
      >
        Delete
      </button>
    )
  }
  it('destructive: Cancel has focus; confirm resolves true, Escape resolves false', async () => {
    const onResult = vi.fn()
    wrap(<Demo onResult={onResult} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete this entry?' })
    expect(screen.getByRole('button', { name: /cancel/i })).toHaveFocus()
    fireEvent.click(screen.getByRole('button', { name: 'Delete entry' }))
    await waitFor(() => expect(onResult).toHaveBeenCalledWith(true))

    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await screen.findByRole('dialog', { name: 'Delete this entry?' })
    fireEvent(dialog, new Event('cancel', { cancelable: true })) // what Escape does
    await waitFor(() => expect(onResult).toHaveBeenLastCalledWith(false))
  })
})

describe('Toast', () => {
  function Demo() {
    const toast = useToast()
    return (
      <>
        <button onClick={() => toast('Entry saved', { tone: 'success' })}>Save</button>
        <button onClick={() => toast('Could not save', { tone: 'error' })}>Fail</button>
      </>
    )
  }
  it('info fades after a few seconds, errors stay until closed', async () => {
    vi.useFakeTimers()
    wrap(<Demo />)
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    fireEvent.click(screen.getByRole('button', { name: 'Fail' }))
    expect(screen.getByRole('status')).toHaveTextContent('Entry saved')
    expect(screen.getByRole('alert')).toHaveTextContent('Could not save')
    await act(async () => {
      vi.advanceTimersByTime(6000)
    })
    vi.useRealTimers()
    await waitFor(() => expect(screen.queryByText('Entry saved')).not.toBeInTheDocument())
    expect(screen.getByText('Could not save')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /close/i }))
    await waitFor(() => expect(screen.queryByText('Could not save')).not.toBeInTheDocument())
  })
})
