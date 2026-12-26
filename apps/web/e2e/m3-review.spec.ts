import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

type Render = { markdown: string; tokens: { cleanup_change: number; selection_change: number; final: number } }

async function openSample(page: Page) {
  await page.goto('/')
  const converted = page.waitForResponse((r) => r.url().endsWith('/api/convert'))
  await page.getByRole('button', { name: 'Try sample' }).click()
  const body = (await (await converted).json()) as { render: Render }
  await expect(page.getByTestId('status')).toContainText('Needs review')
  return body.render
}

/** Wait for the render triggered by `action`, then for the screen to show it. */
async function rendered(page: Page, action: () => Promise<void>) {
  const response = page.waitForResponse((r) => r.url().endsWith('/api/render'))
  await action()
  const body = (await (await response).json()) as Render
  await expect(page.getByTestId('updating')).toHaveCount(0)
  return body
}

test('the demo scenario: find the warning, clean up, leave out the introduction, reset exactly', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  const external: string[] = []
  page.on('request', (r) => {
    if (!r.url().startsWith('http://127.0.0.1:5173')) external.push(r.url())
  })
  const original = await openSample(page)

  // 1. Find the warning: the original opens on page 3 and the placeholder is marked in the output.
  await page.getByRole('button', { name: /Page 3: Possibly scanned page/ }).click()
  await expect(page.getByTestId('source-page')).toHaveText('Page 3 of 4')
  await expect(page.getByTestId('source-highlight')).toBeVisible()
  await expect(page.locator('[aria-current="location"]')).toHaveText('[Page 3 requires review — no readable text extracted]')

  // 2. Preview a removal, then apply it.
  await page.getByText('Show the lines').first().click()
  await expect(page.getByText('Page 2: Rooftop Beekeeping Study - Draft for review')).toBeVisible()
  const cleaned = await rendered(page, () => page.getByLabel(/Remove repeated header/).check())
  await expect(page.getByText('(removed)').first()).toBeVisible()
  await expect(page.getByTestId('markdown')).not.toContainText('Rooftop Beekeeping Study')
  await expect(page.getByTestId('markdown')).toContainText('| Proposed | 0.87 | A\\|B tested |')
  expect(cleaned.tokens.cleanup_change).toBeGreaterThan(0)

  // 3. Leave out a section, and 4. read the two separate changes.
  const chosen = await rendered(page, () => page.getByTestId('sections').getByLabel('Introduction').uncheck())
  await expect(page.getByTestId('markdown')).not.toContainText('twelve-week study')
  await expect(page.getByTestId('cleanup-change')).toHaveText(`−${chosen.tokens.cleanup_change}`)
  await expect(page.getByTestId('selection-change')).toHaveText(`−${chosen.tokens.selection_change}`)
  await expect(page.getByTestId('final-tokens')).toHaveText(String(chosen.tokens.final))
  expect(chosen.tokens.selection_change).toBeGreaterThan(0)

  // 5. Copy and download the final string: both equal the API's Markdown, byte for byte.
  await page.getByRole('button', { name: 'Copy Markdown' }).click()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(chosen.markdown)
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Download .md' }).click()])
  expect(download.suggestedFilename()).toBe('sample-report.md')
  expect(await readFile(await download.path())).toEqual(Buffer.from(chosen.markdown, 'utf8'))

  // 6. Reset: the original extraction, byte-identical.
  const reset = await rendered(page, () => page.getByRole('button', { name: 'Reset choices' }).click())
  expect(reset.markdown).toBe(original.markdown)
  await expect(page.getByTestId('sections').getByLabel('Introduction')).toBeChecked()
  await expect(page.getByLabel(/Remove repeated header/)).not.toBeChecked()

  expect(external).toEqual([]) // nothing left this computer
})

test('a delayed render response never overwrites newer choices', async ({ page }) => {
  await openSample(page)
  let first = true
  await page.route('**/api/render', async (route) => {
    if (first) {
      first = false
      await new Promise((r) => setTimeout(r, 1500)) // the older request answers last
    }
    await route.continue()
  })
  await page.getByLabel(/Remove repeated header/).check()
  await expect(page.getByRole('button', { name: 'Download .md' })).toBeDisabled() // export waits for the matching preview
  await page.getByTestId('sections').getByLabel('Introduction').uncheck()
  await expect(page.getByTestId('updating')).toHaveCount(0)
  await page.waitForTimeout(2000) // give the delayed response time to (wrongly) land
  const md = page.getByTestId('markdown')
  await expect(md).not.toContainText('twelve-week study') // newest choice still applied
  await expect(md).not.toContainText('Rooftop Beekeeping Study')
  await expect(page.getByRole('button', { name: 'Download .md' })).toBeEnabled()
})

test('excluding everything shows why export is off', async ({ page }) => {
  await openSample(page)
  for (const n of [1, 2, 3, 4]) {
    await rendered(page, () => page.getByTestId('pages').getByLabel(`Page ${n}`, { exact: true }).uncheck())
  }
  await expect(page.getByTestId('markdown-empty')).toContainText('Nothing is selected')
  await expect(page.getByRole('button', { name: 'Download .md' })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Copy Markdown' })).toBeDisabled()
})

test('a warning on excluded content says so, and the list stays complete', async ({ page }) => {
  await openSample(page)
  await rendered(page, () => page.getByTestId('pages').getByLabel('Page 3', { exact: true }).uncheck())
  await expect(page.getByTestId('warnings').getByRole('listitem')).toHaveCount(1)
  await expect(page.getByTestId('warnings')).toContainText('This content is left out of the export.')
})

test('budget overage is shown and nothing is cut', async ({ page }) => {
  const original = await openSample(page)
  await page.getByText('Set a token budget').click()
  await page.getByLabel('Token budget', { exact: true }).fill('50')
  const r = await rendered(page, () => page.getByRole('button', { name: 'Set budget' }).click())
  const budget = page.getByTestId('budget')
  await expect(budget).toContainText(`${r.tokens.final} of 50 tokens`)
  await expect(budget).toContainText(`${r.tokens.final - 50} over`)
  await expect(page.getByRole('meter')).toHaveAttribute('aria-valuenow', '50') // full bar, not beyond it
  await expect(page.getByTestId('over-budget')).toContainText('Nothing is cut automatically')
  expect(r.markdown).toBe(original.markdown)

  // Raise the budget: the same meter now shows what is left; then remove it.
  await page.getByRole('button', { name: 'Change' }).click()
  await page.getByLabel('Token budget', { exact: true }).fill('500')
  await rendered(page, () => page.getByRole('button', { name: 'Set budget' }).click())
  await expect(budget).toContainText(`${500 - r.tokens.final} to spare`)
  await rendered(page, () => page.getByRole('button', { name: 'Remove' }).click())
  await expect(page.getByTestId('budget')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Set a token budget' })).toBeVisible()
})

test('on a narrow screen a warning opens the original in its tab', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 })
  await openSample(page)
  await page.getByRole('button', { name: /Page 3: Possibly scanned page/ }).click()
  await expect(page.getByRole('tab', { name: 'Original' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('source-page')).toHaveText('Page 3 of 4')
  // keyboard: arrow keys move between tabs
  await page.getByRole('tab', { name: 'Original' }).press('ArrowRight')
  await expect(page.getByRole('tab', { name: 'Markdown' })).toBeFocused()
  await expect(page.getByTestId('markdown')).toBeVisible()
})

test('clear document returns to the start', async ({ page }) => {
  await openSample(page)
  await page.getByRole('button', { name: 'Clear document' }).click()
  await expect(page.getByRole('button', { name: 'Try sample' })).toBeVisible()
  await expect(page.getByTestId('status')).toHaveCount(0)
})

test('Word: the original is listed by element, and Preview renders the table', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('file-input').setInputFiles(new URL('../../../tests/fixtures/generated/sections.docx', import.meta.url).pathname)
  await expect(page.getByTestId('status')).toContainText('No issues detected')
  await expect(page.getByText('Word files have no fixed pages')).toBeVisible()
  // the two "Method" headings are separate checkboxes; clear the second one
  await rendered(page, () => page.getByTestId('sections').getByLabel('Method').nth(1).uncheck())
  await expect(page.getByTestId('markdown')).toContainText('North site paragraph')
  await expect(page.getByTestId('markdown')).not.toContainText('South site paragraph')
  await rendered(page, () => page.getByRole('button', { name: 'Reset choices' }).click())
  await page.getByRole('tab', { name: 'Preview' }).click()
  const preview = page.getByTestId('preview')
  await expect(preview.getByRole('table').getByRole('cell', { name: 'South' })).toBeVisible()
  await expect(preview.getByRole('heading', { name: 'Two sites compared', level: 1 })).toBeVisible()
  await expect(preview).toContainText('南区') // Unicode survives
})

test('the summary bar stays in view and section sizes predict the saving', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 700 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Try sample' }).click()
  await expect(page.getByTestId('status')).toBeVisible()
  const cleanup = page.getByLabel(/Remove repeated header/)
  await rendered(page, () => cleanup.check())

  const intro = page.getByTestId('sections').locator('li', { hasText: 'Introduction' })
  const size = Number(await intro.getByLabel(/tokens$/).textContent())
  const before = Number((await page.getByTestId('summary-tokens').textContent())!.match(/^[\d,]+/)![0].replace(/,/g, ''))

  // Scrolled down to the checkbox, the summary bar is still on screen and shows the new total.
  await intro.getByRole('checkbox').scrollIntoViewIfNeeded()
  const after = await rendered(page, () => intro.getByRole('checkbox').uncheck())
  const bar = page.getByTestId('summary-bar')
  await expect(bar).toBeInViewport()
  await expect(page.getByTestId('summary-tokens')).toContainText(`${after.tokens.final.toLocaleString()} tokens`)
  expect(Math.abs(before - after.tokens.final - size)).toBeLessThanOrEqual(3)
  await expect(bar.getByRole('button', { name: /Download/ })).toBeEnabled()
})

test('on a wide screen the original and the Markdown stay in view while the panel scrolls', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 700 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Try sample' }).click()
  await expect(page.getByTestId('status')).toBeVisible()
  const intro = page.getByTestId('sections').getByRole('checkbox', { name: /Introduction/ })
  await intro.scrollIntoViewIfNeeded()
  await page.getByTestId('tokens').scrollIntoViewIfNeeded() // far down the panel
  await rendered(page, () => intro.uncheck())
  const bar = await page.getByTestId('summary-bar').boundingBox()
  for (const id of ['pinned-source', 'pinned-output']) {
    const box = (await page.getByTestId(id).boundingBox())!
    expect(box.y).toBeGreaterThanOrEqual(bar!.y + bar!.height) // below the bar, not under it
    await expect(page.getByTestId(id)).toBeInViewport()
  }
  await expect(page.getByTestId('pinned-output')).not.toContainText('# Introduction')
})
