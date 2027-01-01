import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import test from 'node:test'
import { chromium, firefox, webkit } from 'playwright'
import { buildPreview, draftFields, output } from './preview.mjs'

const { path, words, sha, source } = buildPreview()
const html = readFileSync(path, 'utf8')
const viewports = {
  phone: { width: 360, height: 800 },
  desktop: { width: 1440, height: 960 },
}

const memo = JSON.parse(readFileSync(new URL('../research/evidence/729e278-memo.json', import.meta.url), 'utf8'))
const checkpoint = JSON.parse(readFileSync(new URL('../research/evidence/729e278-first-fifteen.json', import.meta.url), 'utf8'))
const study = JSON.parse(readFileSync(new URL('../research/evidence/729e278-local-pair.json', import.meta.url), 'utf8'))
const recovery = JSON.parse(readFileSync(new URL('../research/evidence/729e278-recovery.json', import.meta.url), 'utf8'))
const solar = JSON.parse(readFileSync(new URL('../research/evidence/729e278-solar-retry.json', import.meta.url), 'utf8'))
const names = ['Gemma 3 4B', 'Qwen3 4B Instruct']
const shared = study.models[names[0]].rows.filter(row => row.measured &&
  study.models[names[1]].rows.some(other => other.task === row.task && other.measured))
const paired = new Set(shared.map(row => row.task))

test('Export binds the header and figures to the release and preserves the measured revision', () => {
  const release = 'a'.repeat(40)
  const fields = draftFields(source, release)
  const body = fields['description.md']
  assert.ok(body.startsWith('Development SHA · `' + release + '` · '))
  assert.ok(body.includes('/commit/' + study.source_commit + ')'))
  assert.equal(body.split('/' + release + '/research/figures/').length - 1, 4)
  assert.ok(!body.includes(fields['title.txt']) && !body.includes(fields['subtitle.txt']))
  assert.ok(fields['project-caption.txt'].includes('the ' + paired.size + '-task paired two-model study.'))
  assert.throws(() => draftFields(source, release.slice(1)))
  assert.throws(() => draftFields(fields['writeup.md'], release))
  const positive = names.flatMap(name => study.models[name].rows.filter(r => r.measured && r.score > 0))
  const invalid = positive.filter(r => r.category === 'Positive rubric grade; invalid DOCX')
  assert.ok(body.includes(invalid.length + ' of ' + positive.length + ' positive local grades'))
  assert.ok(body.includes('Neither was scored in the frozen 29-task study.'))
  assert.ok(body.includes('We would test an earlier write'))
})

test('Recovery scores stay separate from the frozen comparison', () => {
  const gaps = names.flatMap(worker => study.models[worker].rows
    .filter(row => !row.measured).map(row => worker + '/' + row.task))
  assert.equal(gaps.length, 6)
  assert.equal(paired.size, 25)
  assert.equal(recovery.original_grades, 52)
  assert.deepEqual(recovery.rows.map(row => row.worker + '/' + row.task).sort(), gaps.sort())
  for (const row of recovery.rows) {
    assert.equal(row.measured, true)
    if (row.worker === names[0]) {
      assert.equal(row.details.model_http_error, 400)
      assert.equal(row.details.successful_worker_ending, false)
      assert.equal(row.score, 0)
    } else {
      assert.ok(html.includes(row.score.toFixed(6)))
    }
  }
})

function comparisonRow(name) {
  const condition = study.models[name]
  const observed = condition.rows.filter(row => row.measured)
  const rows = observed.filter(row => paired.has(row.task))
  assert.equal(condition.rows.length, 29)
  assert.equal(new Set(condition.rows.map(row => row.task)).size, 29)
  assert.equal(observed.length, condition.measured)
  assert.equal(rows.length, paired.size)
  assert.ok(rows.length > 0)
  assert.ok(rows.every(row => Number.isInteger(row.tokens) && row.tokens >= 0))
  assert.ok(condition.rows.filter(row => !row.measured).every(row =>
    row.score === null && row.tokens === null && row.calls === null))
  if (observed.length < 29) assert.equal(condition.full_cohort_mean, null)
  const average = field => rows.reduce((sum, row) => sum + row[field], 0) / rows.length
  return [name, observed.length + '/29', String(rows.length), average('score').toFixed(3),
    Math.round(average('tokens')).toLocaleString('en-US')]
}

test('Gemma solar retries preserve the earlier failures and match weighted scores', () => {
  const failures = recovery.rows.filter(r => r.worker === names[0])
  assert.deepEqual(solar.rows.map(r => r.task).sort(), failures.map(r => r.task).sort())
  assert.ok(failures.every(r => r.evidence_sha256 === solar.previous_results_sha256))
  assert.notEqual(solar.results_sha256, solar.previous_results_sha256)
  assert.equal(solar.exit_code, 0)
  assert.equal(solar.http_errors, 0)
  assert.equal(solar.merged_requests, 14)
  for (const r of solar.rows) {
    assert.equal(r.worker, names[0])
    assert.ok(r.measured && r.successful_worker_ending && r.model_http_error === null)
    assert.equal(r.calls, 8)
    assert.equal(Object.values(r.role_calls).reduce((a, b) => a + b, 0), r.calls)
    assert.equal(r.score, r.rubric.pass_weight / r.rubric.total_weight)
  }
  const review = solar.rows.find(r => r.task === 'solar-supplemental-review')
  const witness = solar.rows.find(r => r.task === 'solar-witness-test-package')
  assert.ok(html.includes('awarded itself ' + review.score.toFixed(3) + ' for supplemental review'))
  assert.ok(html.includes('Witness testing scored ' + witness.score.toFixed(3)))
  assert.equal(witness.rubric.not_rendered + witness.rubric.programmatic, witness.rubric.criteria)
  assert.ok(html.includes(witness.rubric.not_rendered + ' criteria lacked rendered evidence'))
})

test('Writeup word limit and recorded memo evidence', t => {
  t.diagnostic(`${words} words including Markdown syntax`)
  assert.ok(words < 2000, 'Writeup must remain below 2,000 words')
  assert.equal(memo.memo.zip_container, false)
  assert.deepEqual(memo.role_calls, { intake: 1, drawing: 2, spreadsheet: 5 })
  assert.equal(memo.counts.calls, memo.cap)
  assert.equal(memo.counts.changed_file_rechecks, 0)
  assert.equal(memo.memo.matches_both_verifier_copies, true)
  assert.equal(checkpoint.measured + checkpoint.unmeasured, 29)
  assert.equal(checkpoint.measured_rows.length, checkpoint.measured)
  assert.equal(checkpoint.measured_rows.reduce((n, row) => n + row.calls, 0), checkpoint.calls)
  assert.equal(checkpoint.measured_rows.filter(row => row.score === 0).length, 14)
  assert.equal(checkpoint.measured_rows.filter(row => row.score === 1).length, 1)
  assert.equal(checkpoint.unmeasured_by_kind.grader_failed, 4)
  assert.equal(checkpoint.file_integrity.zip_container, false)
  assert.ok(html.includes('None of 43 preflights passed'))
  for (const name of names) {
    const spillway = study.models[name].rows.find(row => row.task === 'emergency-spillway-check')
    assert.equal(spillway.category, 'Positive rubric grade; invalid DOCX')
    assert.ok(html.includes(spillway.score.toFixed(3)))
  }
})

async function checkLayout(page) {
  const overflow = await page.evaluate(() => {
    const width = document.documentElement.clientWidth
    return [...document.querySelectorAll('html, body, article, table, td, img, h1, h2, p')]
      .filter(el => {
        const rect = el.getBoundingClientRect()
        return rect.left < -1 || rect.right > width + 1 || el.scrollWidth > el.clientWidth + 1
      }).map(el => el.tagName + ' ' + el.textContent.slice(0, 40))
  })
  assert.deepEqual(overflow, [], 'Content overflows the viewport or its container')
  const figures = page.getByRole('img')
  assert.equal(await figures.count(), 5)
  const labels = [/Atlas Caliper/, /Memo diagnostic.*no verified repair/i, /workflow.*six roles.*Python/i,
    /Failure breakdown.*29.*Gemma/i, /Score versus worker tokens.*Gemma.*Qwen/i]
  for (const [index, label] of labels.entries()) {
    const image = figures.nth(index)
    assert.match(await image.getAttribute('alt'), label)
    assert.ok(await image.isVisible())
    assert.ok(await image.evaluate(el => el.complete && el.naturalWidth > 0 && el.naturalHeight > 0))
  }
}

async function checkEvidence(page) {
  const article = page.getByRole('article')
  assert.match(await article.getByRole('heading', { level: 1 }).innerText(), /^Atlas Caliper/)
  const text = await article.innerText()
  assert.ok(text.startsWith('Development SHA · ' + (sha ?? 'git rev-parse HEAD') + ' ·'))
  assert.ok(text.includes(memo.score.toFixed(6)))
  assert.ok(text.includes(memo.memo.bytes.toLocaleString('en-US') + ' bytes'))
  assert.match(text, /With four calls, Atlas initially holds back two.*With eight, it holds back three/)
  assert.ok(text.includes('JUDGE_MODEL=' + memo.judge))
  assert.ok(text.includes('The memo diagnostic above is excluded.'))
  assert.match(text, /scored 0\.000 out of 1\.000/)
  assert.match(text, /186,431 input tokens and 10,122 output tokens/)
  assert.match(text, /zero judge calls/)
  assert.match(text, /one agent with six roles sharing a single call budget/)
  assert.match(text, /Both preflights requested corrections. No write followed/)
  assert.match(text, /all seven scripts in valid JSON. All seven failed Python syntax checks/)
  assert.match(text, /It failed because the task container lacked pandas/)
  assert.match(text, /These checks measure file handling/)
  const subtitle = await article.locator('h1 + p em').innerText()
  assert.ok(subtitle.length <= 140 && /six roles.*format.*data.*units/i.test(subtitle))
  const finding = await article.locator('h1 + p + p strong').first().innerText()
  assert.match(finding, /spillway.*Gemma.*0\.919.*Qwen.*1\.000.*plain text/i)
  assert.ok(await article.getByText('A title sheet may legitimately have one row.', { exact: true })
    .evaluate(el => el.tagName === 'STRONG'))
  assert.ok(text.includes('Spreadsheet used 5 of 8 calls'))
  assert.match(text, /1,832-byte Gemma file.*2,370-byte Qwen file/)
  assert.match(text, /Fourteen tasks scored 0\.000.*LES mesh scored 1\.000/)
  assert.match(text, /877-byte.*plain text.*local judge false positive/s)
  assert.match(text, /29-task mean/)
  assert.match(text, /criterion IDs.*All valid grades stand/s)
  assert.equal(await article.locator('table.models + blockquote').count(), 1)
  assert.equal(await article.locator('h2').last().innerText(), 'Verified Capabilities')
  assert.equal(await article.locator('ul').last().locator('li').count(), 3)
  assert.ok(text.includes('12 of 16 listed ZIP paths across 12 tasks'))
  assert.ok(text.includes('48 invalid fixtures') && text.includes('12 structurally valid ZIPs'))
  assert.equal(await article.locator('table.models thead th').last().textContent(), 'Primary failure')
  const handoffs = await article.locator('table:not(.models, .paired) tbody tr td:first-child').allTextContents()
  for (const role of ['Intake', 'Drawing', 'Spreadsheet', 'Project app', 'General engineering', 'Reviewer']) {
    assert.ok(handoffs.some(cell => cell.includes(role)), role)
  }
  const tableRows = selector => article.locator(selector + ' tbody tr').evaluateAll(rows =>
    rows.map(row => [...row.cells].map(cell => {
      const copy = cell.cloneNode(true)
      copy.querySelector('span').remove()
      return copy.textContent.trim()
    })))
  assert.deepEqual(await tableRows('table.paired'), names.map(comparisonRow))
  assert.deepEqual(await tableRows('table.models'), [
    ['GPT-6.1 Terra', 'Earlier pilot', '1', '12', '0.000', (186431 + 10122).toLocaleString('en-US'), 'No usable sheet data'],
    ['Gemma 3 4B', 'Baseline', '1', '8', '0.000', '28,343', 'Three invalid actions'],
    ['Gemma 3 4B', 'Verified', '1', '8', '0.000', '40,263', 'Three invalid actions'],
    ['Gemma 3 4B', 'Structured recovery', '1', '8', '0.000', '97,533', 'Repeated reads without writes'],
    ['Gemma 3 4B', 'Python modules', '1', '8', '0.000', '88,877', 'Invalid Python syntax'],
    ['Gemma 3 4B', 'Syntax guidance', '1', '8', '0.000', '40,162', 'Validation failed before writing'],
    ['Gemma 3 4B', 'Grouped lines', '1', '8', '0.000', '65,907', 'Missing pandas dependency'],
  ], 'Review pilot evidence before changing any measured or planned row')
}

async function checkLinks(page) {
  const repo = 'https://github.com/ab-naidu/Atlas'
  const links = await page.getByRole('link').evaluateAll(anchors =>
    anchors.map(a => [a.innerText.trim(), a.getAttribute('href')]))
  for (const [label, href] of links) {
    assert.ok(label, 'Each source needs a readable label')
    assert.match(href, /^https:\/\/[^\s]+$/, `Unresolved link for ${label}`)
    assert.ok(new URL(href).hostname)
  }
  const targets = new Set(links.map(([, href]) => href))
  for (const path of ['', '/blob/main/research/cooling-pilot.md', '/blob/main/research/README.md',
    '/blob/main/research/evidence/729e278-first-fifteen.json',
    '/blob/main/research/evidence/729e278-local-pair.json',
    '/blob/main/research/serving.md#missing-local-rubric-grades',
    '/blob/main/research/evidence/729e278-memo.json', '/blob/main/tests/test_harness.py']) {
    assert.ok(targets.has(repo + path), `Missing repository reference ${path}`)
  }
  for (const host of ['arxiv.org', 'handbook.ashrae.org', 'nvlpubs.nist.gov']) {
    assert.ok(links.some(([, href]) => new URL(href).hostname === host), `Missing source ${host}`)
  }
}

for (const engine of [chromium, firefox, webkit]) {
  test(engine.name(), async t => {
    const browser = await engine.launch({ headless: true })
    t.after(() => browser.close())
    t.diagnostic(browser.version())
    for (const [size, viewport] of Object.entries(viewports)) {
      await t.test(size, async t => {
        const page = await browser.newPage({ viewport, offline: true, javaScriptEnabled: false })
        t.after(() => page.close())
        const requests = []
        page.on('request', request => {
          if (/^https?:/.test(request.url())) requests.push(request.url())
        })
        // Keep the network disabled, including in WebKit where offline mode blocks file: URLs.
        await page.setContent(html)
        await page.screenshot({ path: join(output, `${engine.name()}-${size}.png`), fullPage: true })
        assert.deepEqual(requests, [], 'Preview must load without contacting any service')
        await checkLayout(page)
        await checkEvidence(page)
        await checkLinks(page)
      })
    }
  })
}
