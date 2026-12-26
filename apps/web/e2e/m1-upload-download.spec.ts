import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'

const fixture = new URL('../../../tests/fixtures/generated/simple.pdf', import.meta.url).pathname

test('upload a PDF, see its text, and download exactly the Markdown the API produced', async ({ page }) => {
  await page.goto('/')
  const converted = page.waitForResponse((r) => r.url().endsWith('/api/convert') && r.status() === 200)
  await page.getByTestId('file-input').setInputFiles(fixture)
  const apiMarkdown: string = (await (await converted).json()).render.markdown

  await expect(page.getByTestId('markdown')).toContainText('Sentinel sentence: the quick brown fox counts 42 hives.')
  await expect(page.getByTestId('doc-name')).toHaveText('simple.pdf')

  const downloading = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download .md' }).click()
  const download = await downloading
  expect(download.suggestedFilename()).toBe('simple.md')
  const bytes = readFileSync(await download.path())
  expect(bytes.equals(Buffer.from(apiMarkdown, 'utf8'))).toBe(true)
})

test('a file that is not a PDF gets a clear message', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('file-input').setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') })
  await expect(page.getByRole('alert')).toContainText('Only PDF and Word (.docx) files are supported.')
})
