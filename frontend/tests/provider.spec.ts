import { createServer } from 'node:http'
import { expect, test } from '@playwright/test'

test('only an explicit local request sends the reviewed context', async ({ page }) => {
  const requests: string[] = []
  const server = createServer((req, res) => {
    let body = ''
    req.on('data', chunk => { body += chunk })
    req.on('end', () => {
      requests.push(body)
      const content = JSON.stringify({ operations: [
        { op: 'set', key: 'stem', value: 99 },
        { op: 'decorate', target: 'uppercase', effect: 'drips', size: 125 },
        { op: 'decorate', target: 'I', effect: 'cut', path: 'M50 32 L80 50 L50 68 L20 50 Z' },
      ] })
      res.end(JSON.stringify({ choices: [{ message: { content } }] }))
    })
  })
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  try {
    const address = server.address()
    if (!address || typeof address === 'string') throw new Error('Missing test port')
    await page.goto('/')
    await page.getByLabel('Describe a change').fill('Make a Halloween font and cut a diamond into I')
    await page.getByRole('button', { name: 'Ask a model' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Chat completions URL').fill('http://127.0.0.1:' + address.port + '/v1/chat/completions')
    await dialog.getByLabel('Model', { exact: true }).fill('fixture')
    await expect(dialog).toContainText('geometric')
    expect(requests).toHaveLength(0)
    await dialog.getByRole('button', { name: 'Send locally and apply' }).click()
    await expect(page.getByText('Rev 1', { exact: true })).toBeVisible()
    await expect(page.getByRole('slider', { name: 'Stroke' })).toHaveValue('99')
    expect(requests).toHaveLength(1)
    expect(JSON.parse(JSON.parse(requests[0]).messages[1].content)).toEqual({
      prompt: 'Make a Halloween font and cut a diamond into I', preset: 'geometric', design: {},
    })
    await page.getByLabel('Describe a change').fill('Use rounded')
    await page.getByLabel('Describe a change').press('Enter')
    await expect(page.getByText('Rev 2', { exact: true })).toBeVisible()
    expect(requests).toHaveLength(1)
    const panel = page.getByLabel('Design panel')
    await expect(panel).toContainText('125 units')
    await expect(panel).toContainText('cut')
    await expect(page.getByLabel('Display text')).toHaveText('ORBIT')
    await page.getByLabel('Describe a change').fill('Make the drips shorter')
    await page.getByLabel('Describe a change').press('Enter')
    await expect(panel).toContainText('100 units')
    await page.getByRole('button', { name: 'Clear all' }).click()
    await expect(page.getByText('Rev 4', { exact: true })).toBeVisible()
    await expect(panel).not.toContainText('Decorations')
    expect(requests).toHaveLength(1)
  } finally {
    server.close()
  }
})
