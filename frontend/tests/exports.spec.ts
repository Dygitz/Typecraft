import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'

test('download validated static and variable fonts without replacing the Regular proof', async ({ page }) => {
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const download = async (label: string, name: string) => {
    await button('Export').click()
    const saved = page.waitForEvent('download', { timeout: 75_000 })
    await button(label).click()
    const file = await saved
    expect(file.suggestedFilename()).toBe(name)
    return readFile(await file.path())
  }
  await page.goto('/')
  await expect(page.getByText('Rev 0', { exact: true })).toBeVisible()
  const proof = () => page.getByLabel('Display text').evaluate(node => getComputedStyle(node).fontFamily)
  const regular = await proof()
  const otf = await download('OTF · Desktop', 'Orbit.otf')
  expect(otf.toString('ascii', 0, 4)).toBe('OTTO')
  const ttf = await download('TTF · Variable', 'Orbit-Variable.ttf')
  const tags = Array.from({ length: ttf.readUInt16BE(4) }, (_, i) =>
    ttf.toString('ascii', 12 + 16 * i, 16 + 16 * i))
  expect(tags).toContain('fvar')
  expect(tags).toContain('gvar')
  const web = await download('WOFF2 · Variable', 'Orbit-Variable.woff2')
  expect(web.toString('ascii', 0, 4)).toBe('wOF2')
  expect(await proof()).toBe(regular)
  await button('Export').click()
  await expect(page.locator('.export-report small')).toHaveCount(3)
  await page.keyboard.press('Escape')

  await button('Lock drawing').click()
  await expect(page.getByText('Rev 1', { exact: true })).toBeVisible()
  await button('Export').click()
  await expect(page.locator('.export-report')).toHaveCount(0)
  await button('TTF · Variable').click()
  await expect(page.getByRole('alert')).toContainText(/locked/i)
  await expect(page.getByText('Rev 1', { exact: true })).toBeVisible()
  await expect(button('Undo')).toBeEnabled()
})
