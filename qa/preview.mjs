import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { Marked } from 'marked'

const research = fileURLToPath(new URL('../research/', import.meta.url))
const root = resolve(research, '..')
const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim()
export const output = fileURLToPath(new URL('../local-runs/writeup-qa/', import.meta.url))

function inlineImage(path) {
  assert.match(path, /^figures\/[\w-]+\.png$/, 'Only local PNG figures are supported')
  return 'data:image/png;base64,' + readFileSync(join(research, path), 'base64')
}

// The release commit is known only after Git records the source. Never replace the study SHA.
export function draftFields(source, sha) {
  assert.match(sha, /^[a-f0-9]{40}$/)
  assert.ok(source.startsWith('Development SHA · `git rev-parse HEAD` · '))
  const markdown = source.replace('`git rev-parse HEAD`', '`' + sha + '`')
  const header = markdown.match(/^# (.+)\r?\n\r?\n\*([^\n]+)\*$/m)
  assert.ok(header, 'Expected a separate title and subtitle')
  const base = 'https://raw.githubusercontent.com/ab-naidu/Atlas/' + sha + '/research/figures/'
  const article = markdown.replaceAll('](figures/', '](' + base)
  assert.equal(article.split(base).length - 1, 4)
  assert.ok(article.trim().split(/\s+/).length < 2000)
  return {
    'writeup.md': article,
    'description.md': article.replace(header[0], '').replace(/(\r?\n){3,}/g, '\n\n'),
    'title.txt': header[1],
    'subtitle.txt': header[2],
    'project-link.txt': 'https://github.com/ab-naidu/Atlas',
    'project-caption.txt': 'Python harness, cooling pilot measurements, verification tests, and the 25-task paired two-model study.',
  }
}

export function buildPreview() {
  const source = readFileSync(join(research, 'writeup.md'), 'utf8')
  const sha = existsSync(join(root, '.git')) ? git('rev-parse', 'HEAD') : null
  const markdown = sha ? source.replace('`git rev-parse HEAD`', '`' + sha + '`') : source
  const parser = new Marked({
    walkTokens(token) {
      assert.notEqual(token.type, 'html', 'Use Markdown instead of raw HTML')
      if (token.type === 'image') token.href = inlineImage(token.href)
    },
    renderer: {
      // Preserve each column heading on narrow screens when rows stack.
      table(token) {
        const first = token.header[0].text
        if (first !== 'Model' && first !== 'Worker') return false
        const kind = first === 'Model' ? 'models' : 'paired'
        const labels = token.header.map(cell => this.parser.parseInline(cell.tokens))
        const headers = labels.map(label => `<th scope="col">${label}</th>`).join('')
        const rows = token.rows.map(row => '<tr>' + row.map((cell, index) =>
          `<td><span aria-hidden="true">${labels[index]}</span>${this.parser.parseInline(cell.tokens)}</td>`
        ).join('') + '</tr>').join('')
        return `<table class="${kind}"><thead><tr>${headers}</tr></thead><tbody>${rows}</tbody></table>`
      },
    },
  })
  const html = `<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>Atlas Caliper | Writeup review</title>
<style>${readFileSync(new URL('preview.css', import.meta.url), 'utf8')}</style>
<main>
<img alt="Atlas Caliper, an AI agent that checks its engineering deliverables" src="${inlineImage('figures/cover.png')}">
<article>${parser.parse(markdown)}</article>
</main>
</html>`
  mkdirSync(output, { recursive: true })
  const path = join(output, 'index.html')
  writeFileSync(path, html)
  return { path, words: markdown.trim().split(/\s+/).length, sha, source }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const { sha, source, words } = buildPreview()
  assert.ok(sha, 'Export from a Git checkout so the development revision can be verified')
  git('diff', '--quiet', sha, '--', 'research/writeup.md', 'research/figures', 'qa/preview.mjs', 'qa/preview.css')
  for (const [name, content] of Object.entries(draftFields(source, sha))) {
    writeFileSync(join(output, name), content, 'utf8')
  }
  console.log(`Local draft only. ${words} words at ${sha}. Files in ${output}`)
}
