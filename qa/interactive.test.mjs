import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync } from 'node:fs'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { chromium, firefox, webkit } from 'playwright'

const root = fileURLToPath(new URL('../', import.meta.url))
const windows = process.platform === 'win32'
const venv = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
const python = process.env.ATLAS_PYTHON || (existsSync(venv) ? venv : 'python')
const viewports = [{ width: 1440, height: 960 }, { width: 375, height: 812 }]

function startDemo(t) {
  const server = spawn(python, ['Atlas.py', '--no-browser'], {
    cwd: root, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'],
    env: { ...process.env, ATLAS_ADVISOR_ENABLED: '0', PYTHONUNBUFFERED: '1', PYTHONDONTWRITEBYTECODE: '1' }
  })
  const closed = new Promise(resolve => server.once('close', resolve))
  function stop() {
    if (!server.pid || server.exitCode !== null || server.signalCode !== null) return
    // A Windows venv launcher may own a second interpreter running the server.
    if (windows) {
      const result = spawnSync('taskkill.exe', ['/PID', String(server.pid), '/T', '/F'],
        { windowsHide: true, stdio: 'ignore', timeout: 5000 })
      if (result.status === 0) return
    }
    server.kill('SIGKILL')
  }
  process.once('exit', stop)
  t.after(async () => {
    stop()
    await closed
    process.off('exit', stop)
  })
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Demo startup timed out')), 30000)
    const lines = createInterface({ input: server.stdout })
    lines.on('line', line => {
      const match = line.match(/http:\/\/127\.0\.0\.1:\d{1,5}\/[A-Za-z0-9_-]{1,256}\//)
      if (match) {
        clearTimeout(timeout)
        resolve(new URL(match[0]))
      }
    })
    function failed() {
      clearTimeout(timeout)
      reject(new Error('Demo exited before announcing its loopback address'))
    }
    server.once('error', failed)
    server.once('exit', failed)
  })
}

async function checkLayout(page) {
  const fits = await page.evaluate(() => {
    const width = document.documentElement.clientWidth
    return document.documentElement.scrollWidth <= width + 1 &&
      [...document.querySelectorAll('main, form, input, button, #status, #expected, #residual')].every(el => {
        const box = el.getBoundingClientRect()
        return box.left >= -1 && box.right <= width + 1
      })
  })
  assert.ok(fits, 'The demo must fit without horizontal scrolling or clipped controls')
}

async function checkDemo(browser, url, viewport, name, folder) {
  const context = await browser.newContext({ viewport, javaScriptEnabled: true, serviceWorkers: 'block' })
  let external = 0
  let errors = 0
  try {
    await context.route('**/*', route => {
      if (new URL(route.request().url()).origin === url.origin) return route.continue()
      external++
      return route.abort()
    })
    await context.routeWebSocket(/.*/, socket => {
      external++
      return socket.close()
    })
    const page = await context.newPage()
    page.setDefaultTimeout(15000)
    page.on('pageerror', () => errors++)
    const screenshot = state => page.screenshot({
      path: join(folder, [name, viewport.width, state].join('-') + '.png'), fullPage: true, animations: 'disabled'
    })
    const fields = ['#length', '#count', '#saved'].map(id => page.locator(id))
    const values = async () => Promise.all(fields.map(async field => Number(await field.inputValue())))
    async function verify(trigger, status, selector, digits) {
      // A status alone can be stale. Require a new response from the real verifier on each run.
      const [response] = await Promise.all([
        page.waitForResponse(r => new URL(r.url()).origin === url.origin &&
          ['fetch', 'xhr'].includes(r.request().resourceType())),
        trigger()
      ])
      const origin = await response.request().headerValue('origin')
      const source = origin === url.origin ? 'local' : origin === null ? 'missing' : 'other'
      assert.ok(response.ok(), 'Local verification failed with HTTP ' + response.status() + ' and ' + source + ' origin')
      await page.waitForFunction(({ status, selector, digits }) =>
        document.querySelector('#status')?.textContent.trim() === status &&
        document.querySelector(selector)?.textContent.replace(/[,\s]/g, '').includes(digits),
      { status, selector, digits })
      assert.ok(await page.locator('#status').isVisible())
      await checkLayout(page)
    }

    const complete = 'Checks complete'
    await verify(() => page.goto(new URL('sample', url).href), complete, '#expected', '1000')
    assert.deepEqual(await values(), [2.5, 4, 1000])
    await screenshot('initial')
    await page.locator('#guide').click()
    assert.ok(await page.locator('#info').isVisible())
    await page.locator('#dismiss').click()
    await page.locator('#details').click()
    assert.match(await page.locator('#formula').innerText(), /1,000 cm/)
    assert.match(await page.locator('#files').innerText(), /survey\.csv/)
    await checkLayout(page)
    await page.locator('#details').click()
    const [file] = await Promise.all([page.waitForEvent('download'), page.locator('#download').click()])
    assert.equal(file.suggestedFilename(), 'atlas-caliper-sample.json')
    const chunks = []
    for await (const chunk of await file.createReadStream()) chunks.push(chunk)
    const record = JSON.parse(Buffer.concat(chunks))
    assert.equal(record.result.expected, 1000)
    assert.equal(record.result.human_review_required, true)
    assert.deepEqual(record.inputs, { length: 2.5, count: 4, saved: 1000 })
    await file.delete()

    await verify(() => page.locator('#mismatch').click(), 'Review on hold', '#residual', '990')
    assert.deepEqual(await values(), [2.5, 4, 10])
    if (viewport.width === 1440) await screenshot('hold')

    await verify(() => page.locator('#reset').click(), complete, '#expected', '1000')
    assert.deepEqual(await values(), [2.5, 4, 1000])
    for (const [i, number] of [3, 2, 600].entries()) await fields[i].fill(String(number))
    await verify(() => page.locator('#run').click(), complete, '#expected', '600')
    assert.deepEqual(await values(), [3, 2, 600])

    await fields[1].fill('0')
    assert.ok(await page.locator('#download').isDisabled())
    if (await page.locator('#run').isEnabled()) await page.locator('#run').click()
    await page.waitForFunction(() => {
      const count = document.querySelector('#count')
      return !count.validity.valid || count.getAttribute('aria-invalid') === 'true' ||
        document.querySelector('#status').textContent.trim() === 'Review on hold' ||
        [...document.querySelectorAll('[role="alert"], #error')].some(el => el.getClientRects().length && el.textContent.trim())
    })
    await checkLayout(page)
  } catch (err) {
    // Playwright navigation diagnostics can include the private URL.
    throw new Error(err.message.replaceAll(url.origin, '[local demo]').replaceAll(url.pathname.slice(1, -1), '[private]'))
  } finally {
    await context.close()
  }
  assert.equal(errors, 0, 'Unexpected browser-side JavaScript errors')
  assert.equal(external, 0, 'Unexpected network request outside the local demo')
}

test('Interactive customer demo', async t => {
  const url = await startDemo(t)
  const output = join(root, 'local-runs', 'customer-qa')
  mkdirSync(output, { recursive: true })
  const folder = mkdtempSync(join(output, 'interactive-'))
  for (const engine of [chromium, firefox, webkit]) {
    await t.test(engine.name(), async t => {
      const browser = await engine.launch()
      t.after(() => browser.close())
      for (const viewport of viewports) {
        await t.test([viewport.width, viewport.height].join('x'), () =>
          checkDemo(browser, url, viewport, engine.name(), folder))
      }
    })
  }
})
