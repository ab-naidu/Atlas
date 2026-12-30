import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import test from 'node:test'
import { pathToFileURL } from 'node:url'
import { chromium, firefox, webkit } from 'playwright'
import { python, root } from './local-workspace.mjs'

const output = join(root, 'local-runs', 'customer-qa')
mkdirSync(output, { recursive: true })
const folder = mkdtempSync(join(output, 'run-'))
const sample = join(folder, 'sample')

function run(args, code) {
  const result = spawnSync(python, ['-m', 'deploy', ...args], {
    cwd: root, encoding: 'utf8', timeout: 30000, env: { ...process.env, ATLAS_ADVISOR_ENABLED: '0' }
  })
  if (result.error) throw result.error
  assert.equal(result.status, code, result.stderr)
  return result.stdout
}

const demo = join(folder, 'demo')
run(['demo', '--out', demo], 0)
const [first] = readdirSync(demo)
const entry = join(demo, first)
const diff = JSON.parse(run(['compare', '--before', join(entry, 'bad/report.json'),
  '--after', join(entry, 'good/report.json')], 0))
assert.deepEqual(diff.changed_checks, [{ number: 1, before: 'mismatch', after: 'pass' }])
assert.equal(diff.changed_files, 1)
assert.equal(diff.human_review_required, true)

run(['init', sample], 0)
run(['init', sample], 2)
const unapproved = join(folder, 'unapproved')
assert.equal(run(['review', '--project', join(sample, 'project'), '--plan', join(sample, 'policy', 'checks.json'),
  '--out', unapproved], 2), '')
assert.equal(existsSync(unapproved), false)
const cases = [
  ['checked', '1000', 0, 'Checks complete', 'pass'],
  ['hold', '10', 1, 'Review on hold', 'mismatch'],
  ['missing', '', 1, 'Review on hold', 'could not be verified']
]
for (const [name, value, code] of cases) {
  writeFileSync(join(sample, 'project', 'issued.csv'), 'total_cm\n' + value + '\n')
  const dest = join(folder, name)
  const args = ['review', '--project', join(sample, 'project'), '--plan', join(sample, 'policy', 'checks.json'), '--out', dest, '--local-demo']
  run(args, code)
  run(args, 2)
  const result = JSON.parse(readFileSync(join(dest, 'report.json')))
  assert.equal(result.status, code === 0 ? 'checked' : 'hold')
  assert.equal(result.human_review_required, true)
  assert.equal(result.advisor, 'off')
  assert.equal(result.approval_mode, 'local_demo')
}

for (const engine of [chromium, firefox, webkit]) {
  test('Customer onboarding · ' + engine.name(), async t => {
    const browser = await engine.launch()
    t.after(() => browser.close())
    for (const width of [360, 1440]) {
      await t.test('First review at ' + width + 'px', async () => {
        // WebKit's offline emulation can reject even file:// navigations.
        // Intercept all external requests before loading the actual local files.
        const page = await browser.newPage({ viewport: { width, height: 900 }, serviceWorkers: 'block' })
        await page.route(/^(?!file:)/i, route => route.abort())
        const external = []
        page.on('request', r => { if (!r.url().startsWith('file:')) external.push(r.url()) })
        try {
          const index = pathToFileURL(join(entry, 'index.html')).href
          await page.goto(index)
          assert.equal(await page.locator('h1').innerText(), 'Your first Atlas review')
          assert.equal(await page.locator('script, form, iframe').count(), 0)
          assert.equal(await page.locator('a').count(), 2)
          assert.match(await page.locator('main').innerText(), /-990 cm/)
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
          await page.screenshot({path: join(entry, engine.name() + '-' + width + '.png'), fullPage: true})
          for (const [sub, heading] of [['good', 'Checks complete'], ['bad', 'Review on hold']]) {
            if (sub === 'bad') await page.goto(index)
            await page.locator('a[href="' + sub + '/report.html"]').click()
            assert.equal(await page.locator('h1').innerText(), heading)
            assert.ok(await page.getByText('Human review required').isVisible())
            assert.ok(await page.getByText('Local demo only. No approved project snapshot was supplied.').isVisible())
          }
          assert.deepEqual(external, [])
        } finally { await page.close() }
      })
      await t.test(width + 'px', async t => {
        const page = await browser.newPage({ viewport: { width, height: 900 }, offline: true })
        t.after(() => page.close())
        const requests = []
        page.on('request', r => requests.push(r.url()))
        for (const [name, , , title, verdict] of cases) {
          const path = join(folder, name)
          await page.setContent(readFileSync(join(path, 'report.html'), 'utf8'))
          assert.equal(await page.locator('h1').innerText(), title)
          assert.match(await page.locator('article').innerText(), new RegExp(verdict))
          assert.ok(await page.getByText('Human review required').isVisible())
          assert.ok(await page.getByText('Local demo only. No approved project snapshot was supplied.').isVisible())
          assert.equal(await page.locator('script, form, iframe, a, button').count(), 0)
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
          if (name === 'hold') {
            assert.deepEqual(await page.locator('dd').allInnerTexts(), ['1,000', '10', 'centimeter', '-990', '0.01'])
          }
          await page.screenshot({ path: join(path, engine.name() + '-' + width + '.png'), fullPage: true })
        }
        assert.deepEqual(requests, [])
      })
    }
  })
}
