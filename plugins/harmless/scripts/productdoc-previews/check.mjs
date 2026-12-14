// Opens each state of a productdoc document in headless Chromium and checks that its scene marked the expected text.
// Usage: PRODUCTDOC_CACHE=<cache> node check.mjs <viewer-url> <out-dir> <state>...
// Prints one JSON line per state, saves one PNG per state in <out-dir>, and exits 0 when all are ok, 1 otherwise, 2 when Chromium does not start, 64 on wrong arguments.
import { createRequire } from 'node:module'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const REACHED_TIMEOUT_MS = 15000
const POLL_MS = 200
const TEXT_LIMIT = 200
const SETTLE_MS = 800
const LOCAL_HOSTS = ['127.0.0.1', 'localhost']
const DIFFMAP_PATH = '/__diffmap/previews/'

if (process.argv.length - 2 < 3) {
  process.stderr.write('usage: node check.mjs <viewer-url> <out-dir> <state>...\n')
  process.exit(64)
}

const [viewerUrl, outDir, ...states] = process.argv.slice(2)
const cache = process.env.PRODUCTDOC_CACHE
const require = createRequire(path.join(cache, 'node_modules', 'index.js'))
const { chromium } = require('playwright')
const { storyNameFromExport } = await import(pathToFileURL(require.resolve('storybook/internal/csf')).href)

let browser
try {
  browser = await chromium.launch()
} catch (error) {
  process.stderr.write(`${String(error.message).split('\n')[0]}\n`)
  process.exit(2)
}

const readMark = (frame) =>
  frame
    .evaluate(() => ({
      reached: document.body.dataset.productdocReached,
      failed: document.body.dataset.productdocFailed,
      text: document.body.innerText,
    }))
    .catch(() => ({}))

const failureText = ({ failed, text = '' }) => {
  const raw = failed ?? text.replace(/\n+/g, ' | ')
  return raw.slice(0, TEXT_LIMIT)
}

const waitForScene = async (page, state, storyName) => {
  const frameKey = new RegExp(`#${state}(&|$)`)
  const deadline = Date.now() + REACHED_TIMEOUT_MS
  let mark = {}
  while (Date.now() < deadline) {
    const frame = page.frames().find((candidate) => frameKey.test(decodeURIComponent(candidate.url())))
    mark = frame ? await readMark(frame) : {}
    if (mark.reached === storyName || mark.failed !== undefined) break
    await page.waitForTimeout(POLL_MS)
  }
  const ok = mark.reached === storyName
  return { ok, text: ok ? '' : failureText(mark) }
}

const firstLine = (error) => String(error?.message ?? error).split('\n')[0].slice(0, TEXT_LIMIT)

const checkState = async (state) => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 2200 } })
  page.setDefaultTimeout(REACHED_TIMEOUT_MS)
  const problems = []
  let clickedAt = Date.now()
  try {
    const storyName = storyNameFromExport(state)
    page.on('request', (request) => {
      const url = new URL(request.url())
      if (/^https?:$/.test(url.protocol) && !LOCAL_HOSTS.includes(url.hostname)) {
        problems.push(`external request: ${request.url()}`)
      }
    })
    page.on('console', (message) => {
      if (message.type() === 'error' && message.location().url.includes(DIFFMAP_PATH)) {
        problems.push(`console error: ${message.text().slice(0, TEXT_LIMIT)} (${message.location().url})`)
      }
    })
    await page.goto(viewerUrl, { waitUntil: 'networkidle', timeout: REACHED_TIMEOUT_MS })
    clickedAt = Date.now()
    await page.getByText(storyName, { exact: true }).first().click()
    const { ok, text } = await waitForScene(page, state, storyName)
    const ms = Date.now() - clickedAt
    await mkdir(outDir, { recursive: true })
    await page.waitForTimeout(SETTLE_MS)
    await page.screenshot({ path: path.join(outDir, `${state}.png`), fullPage: true })
    return { state, ok, ms, text, problems }
  } catch (error) {
    return { state, ok: false, ms: Date.now() - clickedAt, text: firstLine(error), problems }
  } finally {
    await page.close()
  }
}

let allOk = true
try {
  for (const state of states) {
    const result = await checkState(state)
    console.log(JSON.stringify(result))
    if (!result.ok || result.problems.length > 0) allOk = false
  }
} finally {
  await browser.close()
}
process.exitCode = allOk ? 0 : 1
