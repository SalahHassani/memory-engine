// @vitest-environment node
/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

// Every semantic text/background pair must meet WCAG AA in light and dark mode.
const css = readFileSync(fileURLToPath(new URL('./tokens.css', import.meta.url)), 'utf8')

function block(selector: RegExp): Record<string, string> {
  const m = css.match(selector)
  if (!m) throw new Error(`no block ${selector}`)
  const vars: Record<string, string> = {}
  for (const [, k, v] of m[1].matchAll(/--([\w-]+):\s*([^;]+);/g)) vars[k] = v.trim()
  return vars
}
const light = block(/@theme \{([\s\S]*?)\n\}/)
const dark = { ...light, ...block(/:root\[data-theme='dark'\] \{([\s\S]*?)\n {2}\}/) }

function value(vars: Record<string, string>, name: string): string {
  let v = vars[name]
  for (let i = 0; v?.startsWith('var(') && i < 5; i++) v = vars[v.slice(6, -1)]
  if (!v) throw new Error(`unknown token ${name}`)
  return v
}

function oklchToRgb(l: number, c: number, hDeg: number): number[] {
  const h = (hDeg * Math.PI) / 180
  const a = c * Math.cos(h)
  const b = c * Math.sin(h)
  const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s_ = (l - 0.0894841775 * a - 1.291485548 * b) ** 3
  const lin = [
    4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
    -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
    -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
  ]
  return lin.map((x) => Math.min(1, Math.max(0, x))) // linear sRGB, clipped to gamut
}

function luminance(v: string): number {
  let lin: number[]
  const ok = v.match(/oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)/)
  if (ok) lin = oklchToRgb(+ok[1], +ok[2], +ok[3])
  else if (/^#[0-9a-f]{6}$/i.test(v))
    lin = [1, 3, 5].map((i) => {
      const x = parseInt(v.slice(i, i + 2), 16) / 255
      return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4
    })
  else throw new Error(`can't read colour ${v}`)
  return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
}

function contrast(vars: Record<string, string>, fg: string, bg: string): number {
  const [a, b] = [luminance(value(vars, fg)), luminance(value(vars, bg))].sort((x, y) => y - x)
  return (a + 0.05) / (b + 0.05)
}

const TEXT: [string, string][] = [
  ['color-ink', 'color-mist'],
  ['color-ink', 'color-card'],
  ['color-ink', 'color-raised'],
  ['color-soft', 'color-mist'],
  ['color-soft', 'color-card'],
  ['color-soft', 'color-raised'],
  ['color-link', 'color-card'],
  ['color-on-primary', 'color-primary'],
  ['color-on-danger', 'color-danger'],
  ['color-danger-text', 'color-card'],
  ['color-warn-text', 'color-card'],
  ['color-ok-text', 'color-card'],
]
// Non-text UI (focus ring, chart marks) needs 3:1.
const UI: [string, string][] = [
  ['color-focus', 'color-card'],
  ['color-focus', 'color-mist'],
  ['color-chart-1', 'color-card'],
]

describe.each([
  ['light', light],
  ['dark', dark],
])('%s mode contrast', (_name, vars) => {
  it.each(TEXT)('%s on %s is at least 4.5:1', (fg, bg) => {
    expect(contrast(vars, fg, bg)).toBeGreaterThanOrEqual(4.5)
  })
  it.each(UI)('%s on %s is at least 3:1', (fg, bg) => {
    expect(contrast(vars, fg, bg)).toBeGreaterThanOrEqual(3)
  })
})

it('scales keep one hue per colour family', () => {
  for (const fam of ['steel', 'accent', 'ember', 'danger', 'warn', 'ok']) {
    const hues = new Set(
      Object.entries(light)
        .filter(([k]) => new RegExp(`^color-${fam}-\\d+$`).test(k))
        .map(([, v]) => v.match(/oklch\([\d.]+ [\d.]+ ([\d.]+)\)/)?.[1]),
    )
    expect([...hues]).toHaveLength(1)
  }
})
