import { useState } from 'react'
import { motion } from 'framer-motion'
import { pop, rise, stagger } from '../lib/motion'
import { setTheme } from '../lib/theme'

// Development only (`npm run dev`, then open /#/dev/tokens). Never part of the build.
const FAMILIES = ['steel', 'accent', 'ember', 'danger', 'warn', 'ok']
const SHADES = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950]
const SEMANTIC = ['mist', 'card', 'raised', 'line', 'ink', 'soft', 'link', 'focus', 'primary', 'danger']

export default function DevTokens() {
  const [open, setOpen] = useState(false)
  return (
    <main className="mx-auto max-w-5xl space-y-10 p-8">
      <header className="flex items-center gap-2">
        <h1 className="text-2xl font-semibold">Design tokens</h1>
        <button className="btn ml-auto text-sm" onClick={() => setTheme('light')}>
          Light
        </button>
        <button className="btn text-sm" onClick={() => setTheme('dark')}>
          Dark
        </button>
      </header>

      <section className="space-y-2">
        <h2 className="mt-6 text-lg font-semibold">Colour scales</h2>
        {FAMILIES.map((f) => (
          <div key={f} className="flex items-center gap-1">
            <span className="w-16 text-sm muted">{f}</span>
            {SHADES.map((s) => (
              <div
                key={s}
                title={`${f}-${s}`}
                className="h-10 flex-1 rounded-md"
                style={{ background: `var(--color-${f}-${s})` }}
              />
            ))}
          </div>
        ))}
      </section>

      <section>
        <h2 className="mb-2 mt-6 text-lg font-semibold">Semantic colours</h2>
        <div className="grid grid-cols-5 gap-2">
          {SEMANTIC.map((n) => (
            <div key={n} className="card p-2 text-sm">
              <div className="mb-1 h-8 rounded-md" style={{ background: `var(--color-${n})` }} />
              {n}
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="mt-6 text-lg font-semibold">Type</h2>
        <h1 className="text-3xl font-semibold">Heading one: Mein digitaler Zwilling</h1>
        <h3 className="text-lg font-semibold">Heading three: tighter line height than body</h3>
        <p className="max-w-prose">
          Body text: short, left-aligned paragraphs with a comfortable line height. Äpfel, Öl, Übung, Straße.
        </p>
        <p className="muted text-sm">Soft text for hints and secondary details.</p>
        <code>Recovery code 0O0O-1lI1 · 2026-12-17</code>
      </section>

      <section className="space-y-3">
        <h2 className="mt-6 text-lg font-semibold">Controls</h2>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn btn-primary">Save entry</button>
          <button className="btn">Cancel</button>
          <button className="btn" disabled>
            Disabled
          </button>
          <span className="chip">chip</span>
          <button className="btn btn-danger ml-auto">Delete everything</button>
        </div>
        <label className="block max-w-sm text-sm">
          Label above the field
          <input className="input mt-1" placeholder="Example" />
        </label>
        <p className="text-danger-text text-sm">Error text</p>
        <p className="text-warn-text text-sm">Warning text</p>
        <p className="text-ok-text text-sm">Success text</p>
      </section>

      <section className="space-y-3">
        <h2 className="mt-6 text-lg font-semibold">Shadows and motion</h2>
        <div className="flex gap-4">
          {['xs', 'sm', 'md', 'lg'].map((s) => (
            <div
              key={s}
              className="h-20 w-28 rounded-xl bg-[var(--color-card)] p-2 text-sm"
              style={{ boxShadow: `var(--shadow-${s})` }}
            >
              {s}
            </div>
          ))}
        </div>
        <div className="relative">
          <button className="btn" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            Popover
          </button>
          {open && (
            <motion.div
              variants={pop}
              initial="hidden"
              animate="show"
              style={{ transformOrigin: 'top left' }}
              className="card absolute z-10 mt-2 w-56"
            >
              Grows from its trigger.
            </motion.div>
          )}
        </div>
        <motion.ul variants={stagger} initial="hidden" animate="show" className="space-y-1">
          {['first', 'second', 'third', 'fourth'].map((x) => (
            <motion.li key={x} variants={rise} className="card py-2">
              {x} row, 30 ms apart
            </motion.li>
          ))}
        </motion.ul>
      </section>
    </main>
  )
}
