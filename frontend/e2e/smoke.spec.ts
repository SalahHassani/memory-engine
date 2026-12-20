/// <reference lib="dom" />
import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

// Synthetic test passphrase for a throwaway data folder (never a real one).
const PASS = 'alex-beispiel-test-passphrase'

async function unlock(page: Page) {
  await page.goto('/')
  const setup = page.getByRole('button', { name: 'Create my encrypted space' })
  const unlockBtn = page.getByRole('button', { name: 'Unlock', exact: true })
  await expect(setup.or(unlockBtn)).toBeVisible()
  if (await setup.isVisible()) {
    await page.getByLabel('Create a passphrase (at least 10 characters)').fill(PASS)
    await page.getByLabel('Repeat passphrase').fill(PASS)
    await page.getByLabel('I understand that a lost passphrase means lost data.').check()
    await setup.click()
    await page.getByRole('button', { name: 'Not now' }).click() // recovery kit offer
  } else {
    await page.getByLabel('Passphrase', { exact: true }).fill(PASS)
    // Give the backend time to open the encrypted store before timing the UI.
    const response = page.waitForResponse(
      (res) => res.url() === new URL('/api/auth/unlock', page.url()).href && res.request().method() === 'POST',
      { timeout: 15_000 },
    )
    await unlockBtn.click()
    const result = await response
    expect(result.ok(), `Unlock returned HTTP ${result.status()}`).toBe(true)
  }
  // The lock icon is part of the accessible name. Never match "Unlock".
  const lock = page.getByRole('button', { name: /\bLock$/ })
  const tour = page.getByRole('button', { name: 'Skip the tour' })
  await expect(lock.or(tour)).toBeVisible()
  if (await tour.isVisible()) await tour.click() // first-run welcome tour
  await expect(lock).toBeVisible()
}

async function expectNoSeriousA11yIssues(page: Page) {
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  const serious = violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  for (const v of serious) for (const n of v.nodes) console.log(v.id, n.target.join(' '), n.failureSummary)
  expect(serious.map((v) => `${v.id}: ${v.nodes.length} element(s)`)).toEqual([])
}

test('setup screen is accessible', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: /Create my encrypted space|Unlock/ })).toBeVisible()
  await expectNoSeriousA11yIssues(page)
})

test('create the account and unlock', async ({ page }) => {
  await unlock(page)
  await expectNoSeriousA11yIssues(page)
})

test('write a journal entry', async ({ page }) => {
  await unlock(page)
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Journal' }).click()
  await page.getByLabel('Write an entry').fill('Heute habe ich mit Alex Beispiel Fahrradfahren geübt.')
  await page.getByRole('button', { name: 'Save entry' }).click()
  await expect(page.getByText('Fahrradfahren geübt')).toBeVisible()
})

test('Ctrl+K finds the entry', async ({ page }) => {
  await unlock(page)
  await page.keyboard.press('Control+k')
  const box = page.getByRole('dialog', { name: 'Search everything' })
  await expect(box).toBeVisible()
  await box.getByRole('combobox').fill('Fahrradfahren')
  await expect(
    box
      .getByRole('listbox', { name: 'Results' })
      .getByText(/Fahrradfahren/)
      .first(),
  ).toBeVisible()
})

test('Home is accessible in dark mode', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  await unlock(page)
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expectNoSeriousA11yIssues(page)
})

const PAGES = [
  'home',
  'journal',
  'memory',
  'people',
  'goals',
  'insights',
  'dataset',
  'interview',
  'lifestory',
  'opinions',
  'practice',
  'import',
  'twin',
  'growth',
  'health',
  'vault',
  'settings',
]

for (const width of [1280, 360]) {
  test(`every page: accessible, one h1, no sideways scroll at ${width}px`, async ({ page }) => {
    test.setTimeout(120_000)
    await page.setViewportSize({ width, height: 800 })
    await unlock(page)
    const problems: string[] = []
    for (const p of PAGES) {
      await page.goto(`/#/${p}`)
      await page.waitForLoadState('networkidle')
      // let enter animations finish: mid-fade text is faint and fails the contrast check
      await page.waitForFunction(() =>
        document
          .getAnimations()
          .every((a: Animation) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity),
      )
      await page.waitForTimeout(400)
      await page
        .locator('main h1')
        .first()
        .waitFor({ timeout: 3000 })
        .catch(() => {})
      const h1 = await page.locator('main h1').count()
      if (h1 !== 1) problems.push(`${p}: ${h1} h1`)
      const overflow = await page.evaluate<number>('document.documentElement.scrollWidth - window.innerWidth')
      if (overflow > 0) problems.push(`${p}: ${overflow}px sideways scroll`)
      const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
      for (const v of violations.filter((x) => x.impact === 'serious' || x.impact === 'critical'))
        problems.push(`${p}: ${v.id} (${v.nodes.map((n) => n.target.join(' ')).join(', ')})`)
    }
    expect(problems).toEqual([])
  })
}

test('desktop tray hooks: Lock now event and guard link', async ({ page }) => {
  await unlock(page)
  await page.goto('/#/settings/privacy')
  await expect(page.getByRole('tab', { name: 'Privacy & security' })).toHaveAttribute('aria-selected', 'true')
  await page.evaluate("window.dispatchEvent(new Event('me:lock'))")
  await expect(page.getByLabel('Passphrase', { exact: true })).toBeVisible()
})

test('timeline shows a new entry and the weekly numbers count it', async ({ page }) => {
  await unlock(page)
  await page.getByRole('navigation', { name: 'Main' }).first().getByRole('link', { name: 'Journal' }).click()
  await page.getByLabel('Write an entry').fill('Alex Beispiel tried the new climbing gym')
  await page.getByRole('button', { name: 'Save entry' }).click()
  await page.goto('/#/insights')
  await expect(page.getByRole('heading', { level: 1, name: 'Timeline' })).toBeVisible()
  await expect(page.getByText('Alex Beispiel tried the new climbing gym')).toBeVisible()
  await expect(page.locator('.stat').filter({ hasText: 'Entries' }).locator('.stat-value')).not.toHaveText('0')
  await page.getByRole('button', { name: 'Entry', pressed: true }).click()
  await expect(page.getByText('Alex Beispiel tried the new climbing gym')).toHaveCount(0)
})

test('Settings → Files & capture shows Organize files, accessible', async ({ page }) => {
  await unlock(page)
  await page.goto('/#/settings/files')
  await expect(page.getByRole('heading', { name: 'Organize files' })).toBeVisible()
  await expect(page.getByText('Nothing to tidy right now.')).toBeVisible()
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  expect(violations.filter((v) => v.impact === 'serious' || v.impact === 'critical').map((v) => v.id)).toEqual([])
})
