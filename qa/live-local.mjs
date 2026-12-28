#!/usr/bin/env node
// Opt in with "node qa/live-local.mjs" after loading atlas-caliper-gemma on
// the local port 1234. This exercises six real requests, outside npm test.
import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const root = fileURLToPath(new URL('../', import.meta.url))
const windows = process.platform === 'win32'
const python = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
const model = 'atlas-caliper-gemma'
const roles = ['intake', 'drawing', 'spreadsheet', 'general', 'app', 'reviewer']
const brief = 'Check the pipe schedule for unit errors. The total length must not exceed 25 m. Propose corrections and verify them.'
const csv = Buffer.from('section,length_m,count,total_cm\nP-01,2.5,4,1000\nP-02,1.8,3,54\nP-03,1.2,4,480\nP-04,1.4,2,280\n')
const minimalEnv = Object.fromEntries(Object.entries(process.env).filter(([key]) =>
  /^(PATH|SYSTEMROOT|SYSTEMDRIVE|WINDIR|COMSPEC|PATHEXT|TEMP|TMP|TMPDIR|LANG)$/i.test(key)))
let stage = 'initialization'

function launchWorkspace(directory) {
  const program = [
    'import os, sys',
    'sys.path.insert(0, os.getcwd())',
    'from deploy.workspace_server import serve',
    'from deploy.workspace_agents import Profile',
    'p=Profile("atlas-caliper-gemma", "http://127.0.0.1:1234/v1", "local", 0, 0, 0, structured=True)',
    'serve(open_browser=False, models={p.name:p})',
  ].join('\n')
  const child = spawn(python, ['-I', '-B', '-u', '-c', program], {
    cwd: root, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'],
    env: { ...minimalEnv, ATLAS_WORKSPACE_DIR: directory }
  })
  const closed = new Promise(resolve => child.once('close', resolve))
  function stop() {
    if (!child.pid || child.exitCode !== null || child.signalCode !== null) return
    if (windows) {
      // A venv launcher can own a second Python interpreter.
      const result = spawnSync('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'],
        { windowsHide: true, stdio: 'ignore', timeout: 5000, env: minimalEnv })
      if (result.status === 0) return
    }
    child.kill('SIGKILL')
  }
  process.once('exit', stop)
  const ready = new Promise((resolve, reject) => {
    const timeout = setTimeout(reject, 30000)
    const fail = () => { clearTimeout(timeout); reject() }
    child.once('error', fail)
    child.once('exit', fail)
    createInterface({ input: child.stdout }).on('line', line => {
      const match = line.match(/^http:\/\/127\.0\.0\.1:\d{1,5}\/[A-Za-z0-9_-]{1,256}\/$/)
      if (match) {
        clearTimeout(timeout)
        resolve(new URL(match[0]))
      }
    })
  })
  return { ready, async close() { stop(); await closed; process.off('exit', stop) } }
}

function isSample(payload, assisted) {
  return payload.project === 'West loop · Pipe schedule' && payload.brief === brief &&
    payload.files?.length === 1 && payload.files[0].name === 'pipe-schedule.csv' &&
    payload.files[0].data === csv.toString('base64') && payload.save === false &&
    payload.consent === assisted && payload.model === (assisted ? model : 'local')
}

async function readReport(page) {
  await page.locator('#downloadsTab').click()
  const link = page.locator('#result a[download][href$="/review.json"]')
  const [download] = await Promise.all([page.waitForEvent('download'), link.click()])
  try {
    const chunks = []
    let size = 0
    for await (const part of await download.createReadStream()) {
      size += part.length
      assert.ok(size <= 1024 * 1024)
      chunks.push(part)
    }
    return JSON.parse(Buffer.concat(chunks))
  } finally {
    await download.delete()
  }
}

function validate(report, notes) {
  assert.equal(report.model, model)
  assert.equal(report.sample, 'pipe')
  assert.equal(report.status, 'hold')
  assert.equal(report.human_review_required, true)
  assert.equal(report.save, false)
  assert.equal(report.documents.length, 1)
  assert.equal(report.documents[0].sha256, createHash('sha256').update(csv).digest('hex'))
  assert.equal(report.usage.calls, 6)
  assert.equal(report.usage.usd, 0)
  assert.equal(report.usage.incomplete, false)
  for (const value of [report.usage.input, report.usage.output]) assert.ok(Number.isSafeInteger(value) && value > 0)
  assert.deepEqual(report.events.map(e => e.role), roles)
  report.events.forEach((event, i) => {
    assert.ok(event.state === 'complete' && event.advisory === 'accepted' && typeof event.flag === 'boolean')
    assert.ok(typeof event.note === 'string' && event.note.trim() && notes[i].includes(event.note))
    for (const count of [event.tokens.input, event.tokens.output]) assert.ok(Number.isSafeInteger(count) && count >= 0)
  })
  for (const key of ['input', 'output']) {
    assert.equal(report.events.reduce((sum, event) => sum + event.tokens[key], 0), report.usage[key])
  }
  assert.equal(report.repairs.length, 1)
  const [repair] = report.repairs
  assert.ok(repair.before === 54 && repair.after === 540 && repair.unit === 'cm' && repair.verified && repair.proposal)
  assert.ok(report.checks.some(c => c.observed === 54 && c.expected === 540 && c.status === 'mismatch'))
}

async function exercise(browser, url) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1024 }, serviceWorkers: 'block', acceptDownloads: true
  })
  let jobs = 0
  let consented = false
  let blocked = 0
  let errors = 0
  await context.route('**/*', route => {
    const req = route.request()
    const dest = new URL(req.url())
    if (dest.origin === url.origin && dest.pathname.startsWith(url.pathname)) {
      if (req.method() === 'GET') return route.continue()
      if (req.method() === 'POST' && dest.pathname === url.pathname + 'jobs' &&
          (jobs === 0 || (jobs === 1 && consented)) && isSample(req.postDataJSON(), jobs === 1)) {
        jobs++
        return route.continue()
      }
    }
    blocked++
    return route.abort()
  })
  await context.routeWebSocket(/.*/, socket => { blocked++; return socket.close() })
  const page = await context.newPage()
  page.setDefaultTimeout(20000)
  page.on('pageerror', () => errors++)
  const hold = page.locator('#result[data-status="hold"]')
  stage = 'synthetic sample'
  await page.goto(url.href)
  await hold.waitFor()
  assert.equal(jobs, 1)
  stage = 'consent protection'
  await page.locator('#model').selectOption(model)
  await page.locator('#run').click()
  assert.equal(await page.locator('#consent:invalid').count(), 1)
  assert.equal(jobs, 1)
  assert.equal(blocked, 0)
  await page.locator('#consent').check()
  consented = true
  stage = 'local assisted review'
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === 'POST' && r.url() === url.href + 'jobs'),
    page.locator('#run').click()
  ])
  assert.equal(response.status(), 202)
  await hold.waitFor({ timeout: 240000 })
  assert.equal(jobs, 2)
  assert.equal(await page.locator('#consent').isChecked(), false)
  stage = 'six accepted role observations'
  await page.locator('#activityTab').click()
  const notes = await page.locator('#activity .note').allTextContents()
  assert.equal(notes.length, 6)
  const usage = await page.locator('#activity .usage').innerText()
  assert.match(usage, /\b6 model calls\b/)
  assert.match(usage, /\$0\.00 est\./)
  stage = 'downloaded review evidence'
  const report = await readReport(page)
  validate(report, notes)
  stage = 'agent map'
  await page.locator('#agentsNav').click()
  assert.match(await page.locator('#agentRun').innerText(), /\b6 model calls\b/)
  await page.locator('#agentFlow [data-role="general"]').click()
  const detail = await page.locator('#roleDetail').innerText()
  assert.match(detail, /\b54\s+cm\b/)
  assert.match(detail, /\b540\s+cm\b/)
  assert.equal(blocked + errors, 0)
  const folder = join(root, 'local-runs', 'customer-qa')
  mkdirSync(folder, { recursive: true })
  await page.screenshot({ path: join(folder, 'atlas-gemma.png'), fullPage: true, animations: 'disabled' })
  await context.close()
  return { calls: report.usage.calls, accepted: notes.length, input: report.usage.input,
    output: report.usage.output, estimated_usd: report.usage.usd }
}

async function main() {
  const parent = resolve(tmpdir())
  const directory = mkdtempSync(join(parent, 'atlas-gemma-test-'))
  stage = 'isolated workspace startup'
  const workspace = launchWorkspace(directory)
  let browser
  try {
    const url = await workspace.ready
    stage = 'Chromium startup'
    browser = await chromium.launch({ headless: true, env: minimalEnv, args: ['--no-proxy-server'] })
    return await exercise(browser, url)
  } finally {
    try {
      await browser?.close()
    } finally {
      await workspace.close()
      assert.equal(dirname(resolve(directory)), parent)
      assert.match(basename(directory), /^atlas-gemma-test-[A-Za-z0-9]+$/)
      rmSync(directory, { recursive: true, maxRetries: 3 })
    }
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    console.log(JSON.stringify(await main()))
  } catch {
    // Playwright and assertion errors may contain capability URLs or provider output.
    console.error('Local Gemma check failed during ' + stage + '.')
    process.exitCode = 1
  }
}
