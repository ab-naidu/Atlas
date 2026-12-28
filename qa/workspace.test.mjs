import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { createServer } from 'node:http'
import { basename, dirname, join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { chromium, firefox, webkit } from 'playwright'

const root = fileURLToPath(new URL('../', import.meta.url))
const windows = process.platform === 'win32'
const venv = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
const python = process.env.ATLAS_PYTHON || (existsSync(venv) ? venv : 'python')
const previews = join(root, 'local-runs', 'customer-qa')
const viewports = [{ width: 1440, height: 1024 }, { width: 360, height: 800 }]

function startWorkspace(t, gateway) {
  const parent = resolve(tmpdir())
  const directory = mkdtempSync(join(parent, 'atlas-workspace-test-'))
  const server = spawn(python, ['-B', '-u', 'Atlas.py', '--no-browser'], {
    cwd: root, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'],
    env: { ...process.env, ATLAS_WORKSPACE_DIR: directory, ATLAS_WORKSPACE_AI: gateway ? '1' : '0',
      ATLAS_MODEL_KEY: '', ATLAS_MODEL_BASE_URL: gateway || '', ATLAS_RUN_LIMIT_USD: '0.1',
      ATLAS_WORKSPACE_MODELS: '[{"name":"fixture","input_usd":1,"output_usd":2}]' }
  })
  const closed = new Promise(resolve => server.once('close', resolve))
  function stop() {
    if (!server.pid || server.exitCode !== null || server.signalCode !== null) return
    if (windows) {
      // The venv launcher can own a second interpreter. Stop only our child tree.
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
    assert.equal(dirname(resolve(directory)), parent)
    assert.match(basename(directory), /^atlas-workspace-test-[A-Za-z0-9]+$/)
    rmSync(directory, { recursive: true, maxRetries: 3 })
  })
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Workspace startup timed out')), 30000)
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
      reject(new Error('Workspace exited before announcing its private loopback address'))
    }
    server.once('error', failed)
    server.once('exit', failed)
  })
}

async function checkWidth(page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  assert.ok(overflow <= 1, 'Workspace must fit the viewport. Overflow in pixels ' + overflow)
}

async function downloadReport(page) {
  await page.locator('#result #downloadsTab').click()
  const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#result #package').click()])
  try {
    assert.match(download.suggestedFilename(), /\.zip$/i)
    const chunks = []
    for await (const part of await download.createReadStream()) chunks.push(part)
    const contents = spawnSync(python, ['-I', '-S', '-B', '-c', [
      'from io import BytesIO',
      'import json,sys,zipfile',
      'with zipfile.ZipFile(BytesIO(sys.stdin.buffer.read())) as pkg:',
      '    assert pkg.testzip() is None',
      '    assert {"review.json", "review.html", "checks.csv"} <= set(pkg.namelist())',
      '    report = json.loads(pkg.read("review.json"))',
      '    if report["repairs"]:',
      '        csv = pkg.read(report["repairs"][0]["proposal"]).decode("utf-8")',
      '        assert "P-02,1.8,3,540" in csv',
      '    print(json.dumps(report))',
    ].join('\n')], { input: Buffer.concat(chunks), windowsHide: true, timeout: 10000 })
    assert.equal(contents.status, 0, 'Review ZIP and its proposed CSV must be valid')
    const report = JSON.parse(contents.stdout)
    assert.equal(report.model, 'local')
    assert.equal(report.usage.calls, 0)
    assert.equal(report.human_review_required, true)
    assert.deepEqual(report.events.map(e => e.role), ['intake', 'drawing', 'spreadsheet', 'general', 'app', 'reviewer'])
    return report
  } finally {
    await download.delete()
  }
}

async function exercise(browser, engine, viewport, url) {
  const context = await browser.newContext({ viewport, serviceWorkers: 'block', acceptDownloads: true })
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
    page.setDefaultTimeout(20000)
    page.on('pageerror', () => errors++)
    const result = status => page.locator('#result[data-status="' + status + '"]').waitFor({ state: 'visible' })
    await page.goto(url.href)
    await result('hold')
    const findings = await page.locator('#result').innerText()
    assert.match(findings, /\b54\b/)
    assert.match(findings, /\b540\b/)
    await checkWidth(page)
    if (engine === 'chromium') {
      mkdirSync(previews, { recursive: true })
      await page.screenshot({ path: join(previews, 'workspace-' + viewport.width + '.png'),
                              fullPage: viewport.width === 360, animations: 'disabled' })
    }

    assert.match(await page.locator('#agentsNav').innerText(), /Roles\s*6/i)
    await page.locator('#agentsNav').click()
    const agents = page.locator('#agentsPage')
    await agents.waitFor({ state: 'visible' })
    await agents.getByRole('heading', { name: /Agent workflow/ }).waitFor()
    const flow = agents.locator('#agentFlow')
    await flow.waitFor({ state: 'visible' })
    assert.equal(await flow.locator('button[data-role]').count(), 6)
    assert.match(await agents.locator('#agentRun').innerText(), /\b0 model calls\b/)
    await flow.locator('[data-role="general"]').click()
    const detail = agents.locator('#roleDetail')
    const quantities = await detail.innerText()
    assert.match(quantities, /\b54\s+cm\b/)
    assert.match(quantities, /\b540\s+cm\b/)
    await checkWidth(page)
    if (engine === 'chromium') {
      await page.screenshot({ path: join(previews, 'agent-map-' + viewport.width + '.png'),
                              fullPage: true, animations: 'disabled' })
    }
    await flow.locator('[data-role="reviewer"]').click()
    assert.match(await detail.innerText(), /Reviewer/)
    await agents.locator('#pleMode').click()
    const pleFlow = agents.locator('#pleFlow')
    await pleFlow.waitFor({ state: 'visible' })
    const roles = await pleFlow.innerText()
    assert.match(roles, /One agent · Six roles/i)
    assert.match(roles, /One model takes on different roles/i)
    assert.match(roles, /Intake/)
    assert.match(roles, /Reviewer/)
    await checkWidth(page)
    await agents.locator('#workspaceMode').click()
    await flow.waitFor({ state: 'visible' })
    await checkWidth(page)
    await page.locator('#reviewNav').click()
    await result('hold')
    await page.locator('#activityTab').click()
    assert.match(await page.locator('#activity').innerText(), /reviewer/i)
    await page.locator('#evidenceTab').click()
    const evidence = await page.locator('#evidence').innerText()
    assert.match(evidence, /pipe-schedule\.csv/i)
    assert.match(evidence, /SHA-?256/i)
    await checkWidth(page)
    const sample = await downloadReport(page)
    assert.equal(sample.status, 'hold')
    assert.ok(sample.repairs.some(r => Number(r.before) === 54 && Number(r.after) === 540 && r.verified))
    await page.locator('#findingsTab').click()
    await page.locator('#recheck').click()
    await result('checked')
    const corrected = await downloadReport(page)
    assert.equal(corrected.status, 'checked')
    assert.notEqual(corrected.id, sample.id)
    assert.equal(corrected.parent.id, sample.id)
    assert.equal(corrected.parent.source_sha256, sample.documents[0].sha256)
    await page.locator('#result [data-original]').click()
    await page.locator('#prior').waitFor()
    assert.match(await page.locator('#archiveReport').innerText(), /discrepancy found/)
    await page.locator('#past-activityTab').click()
    await page.locator('#archiveReport [data-agents]').click()
    assert.ok((await page.locator('#agentSource').innerText()).includes(sample.id.slice(0,8)))
    await page.locator('#reviewNav').click()
    await page.locator('#exploreAgents').click()
    assert.ok((await page.locator('#agentSource').innerText()).includes(corrected.id.slice(0,8)))
    await page.locator('#reviewNav').click()
    assert.notEqual(corrected.documents[0].sha256, sample.documents[0].sha256)
    assert.ok(corrected.checks.length && corrected.checks.every(c => c.status === 'pass'))

    const label = 'QA pipe ' + engine + ' ' + viewport.width
    const input = Buffer.from('section,length_m,count,total_cm\nV-09,1.25,3,375\n')
    await page.locator('#newProject').click()
    await page.locator('#project').fill(label)
    await page.locator('#brief').fill('Check the pipe schedule for unit errors. The total length must not exceed 4 m.')
    await page.locator('#files').setInputFiles({ name: 'sample.csv', mimeType: 'text/csv', buffer: input })
    await page.locator('#save').check()
    await page.locator('#run').click()
    await result('checked')
    const uploaded = await downloadReport(page)
    assert.equal(uploaded.project, label)
    assert.equal(uploaded.save, true)
    assert.equal(uploaded.documents[0].sha256, createHash('sha256').update(input).digest('hex'))
    assert.ok(uploaded.checks.some(c => c.expected === 375 && c.status === 'pass'))
    await page.locator('#historyNav').click()
    await page.locator('#history').getByText(label, { exact: true }).first().waitFor()
    await checkWidth(page)
    await page.locator('#history .open-report').first().click()
    await page.locator('#prior').waitFor()
    assert.ok((await page.locator('#priorTitle').innerText()).includes(label))
    await page.locator('#archiveReport').waitFor()
    await page.locator('#benchNav').click()
    await page.locator('#bench .bench').waitFor()
    const bench = await page.locator('#bench').innerText()
    for (const label of ['Cooling pilot results', 'Prepared study', 'Study exports']) assert.ok(bench.includes(label))
    for (const label of ['0 of 174 planned attempts', '102 planned attempts require a judge',
      '12 of 16 listed ZIP paths', '4 matched only some', 'blocked all 48 invalid synthetic ZIP cases',
      '12 valid test ZIPs passed the structural checks', 'Separate checks kept 1 on hold',
      'No model calls or grading']) assert.ok(bench.includes(label), label)
    const calibration = page.getByRole('table', { name: 'Local Gemma cooling comparison' })
    assert.equal(await calibration.locator('tbody tr').count(), 2)
    const verified = await calibration.locator('tbody tr').last().innerText()
    for (const label of ['verified', '40,263', 'invalid turns']) assert.ok(verified.includes(label), label)
    const runs = page.getByRole('table', { name: 'Local ZIP authoring comparison' })
    assert.equal(await runs.locator('tbody tr').count(), 4)
    const moduleRow = await runs.locator('tbody tr').nth(1).innerText()
    for (const label of ['Python modules', '747b74d', '88,877', '0 of 7', '0 of 2']) {
      assert.ok(moduleRow.includes(label), label)
    }
    assert.match(await runs.locator('tbody tr').nth(2).innerText(), /Syntax guidance/)
    assert.match(await runs.locator('tbody tr').last().innerText(), /Grouped lines/)
    assert.match(bench, /3 replies reached the length limit/)
    if (engine === 'chromium') {
      await page.locator('.bench-panel').filter({ has: runs }).screenshot({
        path: join(previews, 'authoring-' + viewport.width + '.png'), animations: 'disabled'
      })
    }
    await checkWidth(page)
    const previous = page.getByRole('button', { name: 'Previous pilot' })
    if (await previous.count()) {
      const run = page.locator('#bench .bench-nav strong')
      const initial = await run.innerText()
      await previous.click()
      assert.notEqual(await run.innerText(), initial)
      await page.getByRole('button', { name: 'Next pilot' }).click()
      assert.equal(await run.innerText(), initial)
    }
    await page.locator('#reviewNav').click()
    await page.locator('#newProject').waitFor()
    assert.equal(external, 0, 'Workspace attempted a nonlocal request')
    assert.equal(errors, 0, 'Unexpected browser-side JavaScript errors')
  } catch (err) {
    throw new Error(err.message.replaceAll(url.origin, '[loopback]').replaceAll(url.pathname.slice(1, -1), '[private]'))
  } finally {
    await context.close()
  }
}

test('Offline local engineering workspace', async t => {
  const url = await startWorkspace(t)
  for (const engine of [chromium, firefox, webkit]) {
    await t.test(engine.name(), async t => {
      const browser = await engine.launch()
      t.after(() => browser.close())
      for (const viewport of viewports) {
        await t.test(viewport.width + 'x' + viewport.height, () => exercise(browser, engine.name(), viewport, url))
      }
    })
  }
})

test('Workspace consent, role handoffs and cost using an isolated loopback fixture', async t => {
  const seen = []
  const gateway = createServer(async (req, res) => {
    if (req.method !== 'POST' || req.url !== '/v1/chat/completions') return res.writeHead(404).end()
    let data = ''
    for await (const chunk of req) data += chunk
    const payload = JSON.parse(data)
    seen.push(JSON.parse(payload.messages[1].content))
    const content = JSON.stringify({note: 'Fixture observation ' + seen.length, flag: false})
    res.writeHead(200, {'content-type':'application/json'})
    res.end(JSON.stringify({choices:[{finish_reason:'stop', message:{role:'assistant',content}}],
      usage:{prompt_tokens:100, completion_tokens:10}}))
  })
  await new Promise(resolve => gateway.listen(0, '127.0.0.1', resolve))
  t.after(() => gateway.close())
  const url = await startWorkspace(t, 'http://127.0.0.1:' + gateway.address().port + '/v1')
  const browser = await chromium.launch()
  t.after(() => browser.close())
  const page = await browser.newPage({serviceWorkers:'block'})
  page.setDefaultTimeout(15000)
  await page.route('**/*', route => new URL(route.request().url()).origin === url.origin
    ? route.continue() : route.abort())
  try {
    await page.goto(url.href)
    await page.locator('#result[data-status="hold"]').waitFor()
    await page.locator('#model').selectOption('fixture')
    await page.locator('#run').click()
    assert.equal(seen.length, 0)
    assert.ok(await page.locator('#consent:invalid').count())
    await page.locator('#consent').check()
    await page.locator('#run').click()
    await page.locator('#result[data-status="hold"]').waitFor()
    assert.equal(seen.length, 6)
    assert.equal(seen[1].prior_notes.intake, 'Fixture observation 1')
    assert.equal(seen[5].prior_notes, undefined)
    assert.equal(await page.locator('#consent').isChecked(), false)
    await page.locator('#activityTab').click()
    const activity = await page.locator('#activity').innerText()
    for (const text of ['6 model calls', '660 tokens', '$0.000720', 'Fixture observation 6'])
      assert.ok(activity.includes(text), text)
    assert.match(await page.locator('#agentsNav').innerText(), /Roles\s*6/i)
    await page.locator('#agentsNav').click()
    assert.match(await page.locator('#agentRun').innerText(), /\b6 model calls\b/)
  } catch (err) {
    throw new Error(err.message.replaceAll(url.origin, '[loopback]').replaceAll(url.pathname.slice(1,-1), '[private]'))
  }
})
