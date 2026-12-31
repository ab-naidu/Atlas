import assert from 'node:assert/strict'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { Marked } from 'marked'

const research = fileURLToPath(new URL('../research/', import.meta.url))
export const output = fileURLToPath(new URL('../local-runs/writeup-qa/', import.meta.url))

function inlineImage(path) {
  assert.match(path, /^figures\/[\w-]+\.png$/, 'Only local PNG figures are supported')
  return 'data:image/png;base64,' + readFileSync(join(research, path), 'base64')
}

export function buildPreview() {
  const markdown = readFileSync(join(research, 'writeup.md'), 'utf8')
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
  return { path, words: markdown.trim().split(/\s+/).length }
}
