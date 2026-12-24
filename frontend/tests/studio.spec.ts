import { readFile } from 'node:fs/promises'
import { test, expect } from '@playwright/test'

test('edit and reopen a font, exporting the exact rendered revision', async ({ page }) => {
  // Record the input to the native browser font loader, keeping rendering real.
  await page.addInitScript(() => {
    window.FontFace = class extends FontFace {
      constructor(...args: ConstructorParameters<typeof FontFace>) {
        super(...args)
        const data = args[1]
        if (args[0].startsWith('Proof-') && data instanceof Uint8Array) {
          Object.assign(window, { preview: Array.from(data) })
        }
      }
    }
  })
  await page.goto('/')
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const revision = (n: number) => expect(page.getByText('Rev ' + n, { exact: true })).toBeVisible()
  const prompt = page.getByLabel('Describe a change')
  const submit = async (text: string) => {
    await prompt.fill(text)
    await prompt.press('Enter')
  }
  const download = async (name: string) => {
    const saved = page.waitForEvent('download')
    await button(name).click()
    return saved
  }
  await revision(0)
  await submit('Create a geometric font called Vega')
  await revision(1)
  await expect(page.getByLabel('Display text')).toHaveText('Vega')
  await page.getByLabel('Sample sentence').fill('Rare birds')
  await button('Select R').click()
  await button('Tilt R by 5°').click()
  await revision(2)
  await submit('Make it 10% wider')
  await revision(3)
  const width = page.getByRole('slider', { name: 'Width' })
  await expect(width).toHaveValue('1.1')
  await button('Undo').click()
  await revision(4)
  await expect(width).toHaveValue('1')
  await button('Redo').click()
  await revision(5)
  await expect(width).toHaveValue('1.1')
  await expect(page.getByLabel('Sample sentence')).toHaveValue('Rare birds')
  await submit('Do something impossible')
  await expect(page.getByRole('alert')).toBeVisible()
  await button('Dismiss').click()
  await revision(5)
  const preview = Buffer.from(await page.evaluate(() => (window as Window & { preview?: number[] }).preview!))
  expect(preview.readUInt32BE()).toBe(0x00010000)
  await button('Export').click()
  const ttf = await download('TTF · Desktop')
  expect(ttf.suggestedFilename()).toBe('Vega.ttf')
  expect((await readFile(await ttf.path())).equals(preview)).toBe(true)
  await button('Export').click()
  const web = await download('WOFF2 · Web')
  expect((await readFile(await web.path())).toString('ascii', 0, 4)).toBe('wOF2')
  await button('Save project').click()
  const archive = await download('Save without prompt text')
  await button('Reset').click()
  await revision(6)
  page.once('dialog', dialog => dialog.accept())
  await page.getByLabel('Project file').setInputFiles(await archive.path())
  await revision(5)
  await expect(width).toHaveValue('1.1')
  await expect(page.getByLabel('Display text')).toHaveText('Vega')
  await page.getByRole('button', { name: /^Revision 1\b/ }).click()
  await revision(6)
  await expect(width).toHaveValue('1')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => page.locator('.word').evaluate(e => e.scrollWidth <= e.clientWidth)).toBe(true)
})
