import { createServer } from 'node:http'
import { expect, test } from '@playwright/test'

const brief = {
  version: 1, concept: 'Melting candy letters for a sign',
  metrics: { cap_height: 700, x_height: 490, ascender: 750, descender: -200,
    stem: 140, advance: 620, sidebearing: 40, slant: 0 },
  strokes: 'Heavy curves', terminals: 'Bulbous ends', counters: 'Narrow ovals',
  motifs: ['Drips below the baseline'], constraints: ['Repeat the round bowls in B and O.'],
}
const drawings = {
  B: { advance: 610, path: 'M40 0 L40 700 L290 700 C590 700 620 450 445 370 C640 310 590 0 350 0 Q308 0 308 -85 C308 -175 223 -175 223 -85 Q223 0 175 0 Z M205 415 L250 415 C420 415 420 570 250 570 L205 570 Z M205 130 L265 130 C450 130 450 290 265 290 L205 290 Z' },
  O: { advance: 640, path: 'M40 350 C40 825 600 825 600 350 Q600 110 425 20 C374 -5 440 -115 360 -115 C300 -115 346 -5 286 -5 Q40 0 40 350 Z M210 350 C210 630 430 630 430 350 C430 65 210 65 210 350 Z' },
}

test('design, compare, lock, refine and expand without replacing the approved font', async ({ page }) => {
  const requests: object[] = []
  const server = createServer((req, res) => {
    let body = ''
    req.on('data', chunk => { body += chunk })
    req.on('end', () => {
      const context = JSON.parse(JSON.parse(body).messages[1].content)
      requests.push(context)
      if (context.prompt === 'Stall') return
      const answer = !context.letters ? brief
        : context.current ? { glyphs: { O: { ...drawings.O, advance: 760 } } }
        : context.references ? { glyphs: Object.fromEntries([...context.letters].map(c => [c, drawings.B])) }
        : { glyphs: drawings }
      res.end(JSON.stringify({ choices: [{ message: { content: JSON.stringify(answer) } }] }))
    })
  })
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  try {
    const address = server.address()
    if (!address || typeof address === 'string') throw new Error('Missing test port')
    const button = (name: string) => page.getByRole('button', { name, exact: true })
    const send = button('Send locally and preview')
    const accept = button('Accept preview')
    await page.goto('/')
    await button('New design').click()
    await page.getByRole('button', { name: /haunted candy shop/i }).click()
    await expect(page.getByLabel('Starting letters')).toHaveValue('BOO')
    await button('Cloud').click()
    await button('Use Groq settings').click()
    await expect(page.getByLabel('Model', { exact: true })).toHaveValue('openai/gpt-oss-120b')
    await button('Local').click()
    await page.getByLabel('Family name').fill('Night Candy')
    await page.getByLabel('Starting letters').fill('BOO')
    await page.getByLabel('Describe your font').fill('A Halloween candy shop')
    await page.getByLabel('Chat completions URL').fill('http://127.0.0.1:' + address.port + '/v1/chat/completions')
    await page.getByLabel('Model', { exact: true }).fill('fixture')
    await expect(page.getByText(/up to 4 attempts/)).toBeVisible()
    expect(requests).toHaveLength(0)
    await send.click()
    await expect(accept).toBeVisible()
    await expect(button('Export proof TTF')).toHaveCount(0)
    await expect(page.getByText(brief.concept)).toBeVisible()
    await button('Discard preview').click()
    await send.click()
    await accept.click()
    await expect(page.getByText(/Partial proof · 3\/95/)).toBeVisible()
    await button('Select B').click()
    await button('Lock selection').click()
    await expect(button('Unlock selection')).toBeVisible()
    await page.getByLabel('Describe a change').fill('Widen it')
    await expect(send).toBeDisabled()
    await button('Clear selection').click()
    await button('Select O').click()
    await send.click()
    await button('Before').click()
    await expect(page.getByText('Revision 1', { exact: true })).toBeVisible()
    await button('After').click()
    await expect(page.getByText('Revision 2', { exact: true })).toBeVisible()
    expect(requests[4]).toEqual({ prompt: 'Widen it', letters: 'O', brief, current: { O: drawings.O } })
    await accept.click()
    await button('Expand set').click()
    await expect(page.getByLabel('Request budget')).toHaveValue('1')
    await send.click()
    await accept.click()
    expect(requests[5]).toMatchObject({ letters: 'ACDE' })
    await expect(page.getByText(/Partial proof · 7\/95/)).toBeVisible()
    await button('Undo').click()
    await expect(page.getByText(/Partial proof · 3\/95/)).toBeVisible()
    await button('Redo').click()
    await button('History').click()
    await expect(page.getByText(/Added 4 characters/)).toBeVisible()
    await page.getByRole('button', { name: /^Checks/ }).click()
    await expect(page.getByText(/Missing characters/)).toBeVisible()
    const file = page.waitForEvent('download')
    await button('Export proof TTF').click()
    expect((await file).suggestedFilename()).toBe('Night Candy-Proof.ttf')
    const saved = page.waitForEvent('download')
    await button('Save project').click()
    const path = await (await saved).path()
    await button('Presets').click()
    await page.getByLabel('Project file').setInputFiles(path)
    await expect(page.getByText(/Partial proof · 7\/95/)).toBeVisible()
    await expect(page.getByText('1 locked')).toBeVisible()
    await button('Presets').click()
    await button('New design').click()
    await page.getByLabel('Describe your font').fill('Stall')
    await page.getByLabel('Chat completions URL').fill('http://127.0.0.1:' + address.port + '/v1/chat/completions')
    await page.getByLabel('Model', { exact: true }).fill('fixture')
    expect(requests).toHaveLength(6)
    await send.click()
    await expect.poll(() => requests.length).toBe(7)
    await button('Cancel').click()
    await expect(send).toBeEnabled()
    await expect(accept).toHaveCount(0)
  } finally {
    server.closeAllConnections()
    server.close()
  }
})
