import { expect, test } from '@playwright/test'
import path from 'node:path'

const fixtures = path.resolve(import.meta.dirname, '../../../tests/fixtures/generated')

test('the demo report flags its scanned page and keeps export available', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('file-input').setInputFiles(path.join(fixtures, 'report.pdf'))
  await expect(page.getByTestId('status')).toContainText('Needs review')
  await expect(page.getByTestId('warnings')).toContainText('Page 3')
  await expect(page.getByTestId('markdown')).toContainText('[Page 3 requires review — no readable text extracted]')
  await expect(page.getByTestId('markdown')).toContainText('| Proposed | 0.87 | A\\|B tested |')
  await expect(page.getByRole('button', { name: 'Download .md' })).toBeEnabled()
})

test('a fully scanned PDF cannot be exported as if it were text', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('file-input').setInputFiles(path.join(fixtures, 'scanned.pdf'))
  await expect(page.getByTestId('status')).toContainText('No text recovered')
  await expect(page.getByRole('button', { name: 'Download .md' })).toBeDisabled()
  await expect(page.getByRole('button', { name: 'Copy Markdown' })).toBeDisabled()
})

test('a Word document converts with its table between the paragraphs', async ({ page }) => {
  await page.goto('/')
  await page.getByTestId('file-input').setInputFiles(path.join(fixtures, 'basic.docx'))
  const md = page.getByTestId('markdown')
  await expect(md).toContainText('The paragraph before the table.')
  const text = await md.innerText()
  expect(text.indexOf('before the table')).toBeLessThan(text.indexOf('| River | 12 | -0.5 |'))
  expect(text.indexOf('| River | 12 | -0.5 |')).toBeLessThan(text.indexOf('after the table'))
  await expect(page.getByTestId('status')).toContainText('No issues detected')
})
