import { expect, test, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

// Recorded from a synthetic phantom series (no patient data, D13).
const done = JSON.parse(fs.readFileSync(path.join(import.meta.dirname, 'fixture-result.json'), 'utf8'))
done.result.decision = {
  status: 'consensus', route: 'deterministic', candidates: [], stage_a_image: 8, final_image: 8, llm_image: null,
  confidence: 'high', rationale: [], audit_notes: [], model: null,
  votes: [
    { key: 'homogeneity', label: 'Signal homogeneity (1 − CoV)', image_no: 8, enabled: true, note: '' },
    { key: 'banding', label: 'Banding detector (least myocardium in a band)', image_no: 8, enabled: true, note: '' },
    { key: 'neural', label: 'ViT + BiLSTM sequence ranker (Exp 17)', image_no: null, enabled: false, note: 'Not enabled in this deployment.' },
  ],
  tools: [
    { key: 'homogeneity', label: 'Signal homogeneity (1 − CoV)', image_no: 8, enabled: true, note: '' },
    { key: 'banding', label: 'Banding detector (least myocardium in a band)', image_no: 8, enabled: true, note: '' },
    { key: 'banddepth', label: 'Band depth (shallowest dark band over the myocardium)', image_no: 9, enabled: true, note: '' },
    { key: 'nullmap', label: 'Band-null distance (heart muscle furthest from a dark band)', image_no: 8, enabled: true, note: '' },
    { key: 'neural', label: 'ViT + BiLSTM sequence ranker', image_no: null, enabled: false, note: 'Off for this analysis.' },
  ],
}
const shots = process.env.SHOTS_DIR

async function mockApi(page: Page, opts: { failCode?: boolean; restart?: boolean; block?: boolean } = {}) {
  let polls = 0
  await page.route('**/api/session', (r) => r.request().headers()['x-access-code'] === 'demo'
    ? r.fulfill({ status: 204, body: '' }) : r.fulfill({ status: 401, json: { detail: "That access code didn't work." } }))
  await page.route('**/api/health', (r) => r.fulfill({ json: { ok: true, version: '0.1.0', selector: 'x', model_loaded: true,
    llm_report_enabled: false, access_code_required: true, jobs_in_progress: 0, neural_available: true, neural_default: true,
    protocol: { min_hz: -150, step_hz: 25, sign_convention: 'UNCONFIRMED', sign_confirmed: false } } }))
  await page.route('**/api/analyses', (r) =>
    opts.failCode ? r.fulfill({ status: 401, json: { detail: "That access code didn't work." } })
      : r.fulfill({ status: 202, json: { id: 'fixture' } }))
  await page.route('**/api/analyses/fixture', (r) => {
    polls++
    if (opts.restart) return r.fulfill({ status: 404, json: { detail: 'gone' } })
    if (opts.block) return r.fulfill({ json: { ...done, stage: 'failed', result: null, issues: [
      { code: 'MIXED_SERIES', severity: 'block', message: '2 series were found in one upload (A, B).', fix: 'Upload one frequency-scout series at a time.' }] } })
    if (polls < 3) return r.fulfill({ json: { ...done, stage: polls === 1 ? 'reading' : 'segmenting', result: null } })
    return r.fulfill({ json: done })
  })
  await page.route('**/api/feedback', (r) => r.fulfill({ status: 204, body: '' }))
}

async function signedIn(page: Page) {
  await page.addInitScript(() => localStorage.setItem('cinescout.accessCode', 'demo'))
  await page.goto('/#/app')
  await expect(page.getByRole('heading', { name: 'Choose the best frequency offset.' })).toBeVisible()
}

async function addFiles(page: Page) {
  await page.locator('input[type=file]').first().setInputFiles(
    Array.from({ length: 12 }, (_, i) => ({ name: `img${i + 2}.dcm`, mimeType: 'application/dicom', buffer: Buffer.from('DICM') })))
}

test('hero → sign in → upload → analysing → result → feedback', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Find the optimal frequency offset at 3.0T automatically' })).toBeVisible()
  if (shots) { await page.waitForTimeout(500); await page.screenshot({ path: `${shots}/0-hero.png`, fullPage: true }) }
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Access code').fill('demo')
  if (shots) await page.screenshot({ path: `${shots}/0-signin.png` })
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.getByRole('heading', { name: 'Choose the best frequency offset.' })).toBeVisible()
  if (shots) await page.screenshot({ path: `${shots}/1-upload.png`, fullPage: true })
  await addFiles(page)
  await expect(page.getByText('12 files')).toBeVisible()
  await page.getByRole('button', { name: 'Analyse' }).click()
  await expect(page.getByRole('heading', { name: 'Analysing the series' })).toBeVisible()
  if (shots) await page.screenshot({ path: `${shots}/2-analysing.png` })
  await expect(page.getByRole('heading', { name: 'Image 8' })).toBeVisible({ timeout: 10_000 })
  await expect(page.getByText('Hz unconfirmed')).toBeVisible()
  await expect(page.getByText('Standard report')).toBeVisible()
  await expect(page.getByLabel('Image 1 missing')).toBeVisible()
  if (shots) await page.screenshot({ path: `${shots}/3-result.png`, fullPage: true })

  // Side by side, then the report's sources in plain words, then the table's verdicts.
  const compare = page.getByRole('region', { name: 'The choice, side by side' })
  await expect(compare.getByRole('button', { name: /^Compare image/ }).first()).toContainText('Recommended')
  await compare.getByRole('button', { name: /^Compare image 9,/ }).click()
  await expect(page.getByRole('dialog')).toContainText('Image 9')
  await page.keyboard.press('Escape')
  const report = page.getByRole('region', { name: 'Why this image' })
  await report.getByRole('button', { name: /^Source facts/ }).first().click()
  await expect(report.getByText('Recommended: image 8.')).toBeVisible()
  await expect(report).not.toContainText(/\bF\d/)
  await expect(page.getByRole('row', { name: /Recommended/ })).toHaveCount(1)

  // Pipeline walkthrough: a replay of the finished result, one step at a time.
  const walk = page.locator('section.walk')
  await expect(page.getByRole('heading', { name: 'How CineScout got here' })).toBeVisible()
  await expect(walk.getByRole('heading', { name: 'Read and order the scout' })).toBeVisible()
  await walk.getByRole('tab', { name: /Segment the LV/ }).click()
  await expect(walk.getByRole('heading', { name: 'Segment the left ventricle' })).toBeVisible()
  await expect(walk.getByText("Each image's own mask vs the consensus (Dice)")).toBeVisible()
  await expect(walk.getByRole('list', { name: 'Segmentation classes' })).toContainText('RV blood pool')
  if (shots) await walk.screenshot({ path: `${shots}/3b-walk-heart.png` })
  await walk.getByRole('slider', { name: 'Image' }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(walk.locator('.hud').getByText(/IMG 09/)).toBeVisible()
  await page.keyboard.press('ArrowLeft')
  await walk.getByRole('tab', { name: /Measure/ }).click()
  await expect(walk.getByText('Homogeneity (1 − CoV), higher is more even')).toBeVisible()
  if (shots) await walk.screenshot({ path: `${shots}/3c-walk-measure.png` })
  await walk.getByRole('button', { name: /Next: Tool findings/ }).click()
  await expect(walk.getByRole('heading', { name: 'What each tool found' })).toBeVisible()
  await expect(walk.getByText('Band depth (shallowest dark band over the myocardium)')).toBeVisible()
  if (shots) await walk.screenshot({ path: `${shots}/3d-walk-vote.png` })
  await walk.getByRole('tab', { name: /Check & arbitrate/ }).click()
  await expect(walk.getByRole('heading', { name: 'How this image was chosen' })).toBeVisible()
  await expect(walk.getByText('Clear choice')).toBeVisible()
  if (shots) await walk.screenshot({ path: `${shots}/3e-walk-decide.png` })
  await walk.getByRole('tab', { name: /Verified report/ }).click()
  await expect(walk.getByText('Passed')).toBeVisible()
  if (shots) await walk.screenshot({ path: `${shots}/3f-walk-report.png` })

  await page.getByRole('button', { name: /^Image 9,/ }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  if (shots) await page.screenshot({ path: `${shots}/4-sheet.png` })
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toBeHidden()

  await page.getByRole('tab', { name: /Band-null map/ }).click()
  await expect(page.getByAltText(/Band-null map/)).toBeVisible()

  await page.getByRole('button', { name: 'Choose another' }).click()
  await page.getByRole('button', { name: /^Image 9,/ }).click()
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.getByText('Thanks — saved')).toBeVisible()
})

test('landing: the scan slider moves by image and stays within the series', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const slider = page.getByRole('slider', { name: 'Frequency offset' })
  await slider.press('End')
  await expect(slider).toHaveAttribute('aria-valuetext', 'Image 13, −150 Hz, Too much banding')
  await slider.press('ArrowRight')
  await slider.press('ArrowLeft')
  await expect(slider).toHaveAttribute('aria-valuetext', /^Image 12,/)
  await slider.press('Home')
  await expect(slider).toHaveAttribute('aria-valuetext', /^Image 1, \+150 Hz/)
  const box = (await slider.boundingBox())!
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2)
  await expect(slider).toHaveAttribute('aria-valuetext', /^Image 7, 0 Hz, Acceptable/)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
})

test('wrong access code is shown next to the field', async ({ page }) => {
  await mockApi(page)
  await page.goto('/#/signin')
  await page.getByLabel('Access code').fill('nope')
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect(page.getByText("That access code didn't work.")).toBeVisible()
  await expect(page.getByLabel('Access code')).toHaveAttribute('aria-invalid', 'true')
})

test('workspace without a code redirects to sign in', async ({ page }) => {
  await mockApi(page)
  await page.goto('/#/app')
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})

test('code rejected at upload sends you back to sign in', async ({ page }) => {
  await mockApi(page, { failCode: true })
  await signedIn(page)
  await addFiles(page)
  await page.getByRole('button', { name: 'Analyse' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await expect(page.getByText(/Sign in again/)).toBeVisible()
})

test('block issue returns to upload with message, fix and files kept', async ({ page }) => {
  await mockApi(page, { block: true })
  await signedIn(page)
  await addFiles(page)
  await page.getByRole('button', { name: 'Analyse' }).click()
  await expect(page.getByRole('alert')).toContainText('Upload one frequency-scout series at a time.')
  await expect(page.getByText('12 files')).toBeVisible()
  if (shots) await page.screenshot({ path: `${shots}/5-block.png` })
})

test('server restart while polling asks to upload again', async ({ page }) => {
  await mockApi(page, { restart: true })
  await signedIn(page)
  await addFiles(page)
  await page.getByRole('button', { name: 'Analyse' }).click()
  await expect(page.getByText(/server restarted/)).toBeVisible()
  await page.getByRole('button', { name: 'Upload again' }).click()
  await expect(page.getByText('12 files')).toBeVisible()
})

test('a status reply that arrives after Cancel does not reopen the analysis', async ({ page }) => {
  await mockApi(page)
  let release = () => {}
  const held = new Promise<void>((r) => { release = r })
  await page.route('**/api/analyses/fixture', async (r) => { await held; await r.fulfill({ json: done }) })
  await signedIn(page)
  await addFiles(page)
  const asked = page.waitForRequest('**/api/analyses/fixture')
  await page.getByRole('button', { name: 'Analyse' }).click()
  await asked
  await page.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByText('12 files')).toBeVisible()
  const answered = page.waitForResponse('**/api/analyses/fixture')
  release()
  await answered
  await page.waitForTimeout(300)
  await expect(page.getByText('12 files')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Image 8' })).toBeHidden()
})

test('the neural ranker can be switched off, is sent with the upload and is remembered', async ({ page }) => {
  await mockApi(page)
  await signedIn(page)
  const sw = page.getByRole('switch', { name: 'Neural ranker' })
  await expect(sw).toBeChecked()
  if (shots) await page.screenshot({ path: `${shots}/switch-on.png`, fullPage: true })
  await sw.click()
  await expect(sw).not.toBeChecked()
  await addFiles(page)
  if (shots) await page.screenshot({ path: `${shots}/switch-off.png`, fullPage: true })
  const sent = page.waitForRequest((r) => r.method() === 'POST' && r.url().endsWith('/api/analyses'))
  await page.getByRole('button', { name: 'Analyse' }).click()
  expect((await sent).postData()).toMatch(/name="neural"\s+false/)
  await page.reload()
  await expect(sw).not.toBeChecked()
})

test('printing gives a clean report instead of the app', async ({ page }) => {
  await mockApi(page)
  await signedIn(page)
  await addFiles(page)
  await page.getByRole('button', { name: 'Analyse' }).click()
  await expect(page.getByRole('heading', { name: 'Image 8' })).toBeVisible({ timeout: 10_000 })
  await expect(page.getByRole('heading', { name: 'Reasoning' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Print report' })).toBeVisible()
  await page.emulateMedia({ media: 'print' })
  await page.evaluate(() => dispatchEvent(new Event('beforeprint')))
  const doc = page.locator('article.pr')
  await expect(doc.getByText('Frequency offset report')).toBeVisible()
  await expect(doc.getByRole('row')).toHaveCount(done.result.images.length + 1)
  await expect(doc).not.toContainText(/\[F\d/)
  await expect(page.locator('#root')).toBeHidden()
  await page.evaluate(() => dispatchEvent(new Event('afterprint')))
  await expect(doc).toHaveCount(0)
})

test('a scout without a good offset shows the beta scanner advice', async ({ page }) => {
  await mockApi(page)
  await page.route('**/api/analyses/fixture', (r) => r.fulfill({ json: { ...done, result: { ...done.result, advice: {
    level: 'reshim', headline: 'No offset is good enough: re-shim and repeat the scout', version: '0.1.0-beta',
    findings: ['Every image is above the banding limit of 8% [F9,F20].', 'The lowest banding is in image 4, with 9.1% of the heart muscle in a dark band [F20].'],
    steps: [
      { title: 'Re-shim on the heart', detail: 'Place the shim volume tightly over the heart, without lung, liver or chest wall where possible, and use a higher-order shim if the scanner offers one.', sources: [{ label: 'Rajiah et al., RadioGraphics 2025', url: 'https://doi.org/10.1148/rg.230200' }] },
      { title: 'Adjust the frequency again and repeat the scout', detail: 'Use the same breath-hold position as for the shim, then analyse the new scout here.', sources: [] },
      { title: 'If bands remain, shorten the TR', detail: 'A slightly lower resolution or a higher bandwidth shortens the TR and moves the dark bands further apart.', sources: [] },
    ],
    checks: ['Is the shim volume on the heart?', 'Is there an implant, a valve or metal near the heart?'],
  } } } }))
  await signedIn(page)
  await addFiles(page)
  await page.getByRole('button', { name: 'Analyse' }).click()
  const card = page.getByRole('region', { name: 'Scanner advice' })
  await expect(card.getByText('above the banding limit of 8%')).toBeVisible({ timeout: 10_000 })
  await expect(card.getByText('Beta · not clinically confirmed')).toBeVisible()
  await expect(card.getByRole('listitem').first()).toContainText('Re-shim on the heart')
  if (shots) await card.screenshot({ path: `${shots}/4-advice.png` })
})
