import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { createInterface } from 'node:readline'
import { fileURLToPath } from 'node:url'

export const root = fileURLToPath(new URL('../', import.meta.url))
const windows = process.platform === 'win32'
const venv = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
export const python = process.env.ATLAS_PYTHON || (existsSync(venv) ? venv : 'python')

export function startWorkspace(t, gateway) {
  const parent = resolve(tmpdir())
  const directory = mkdtempSync(join(parent, 'atlas-workspace-test-'))
  const server = spawn(python, ['-B', '-u', 'Atlas.py', '--no-browser'], {
    cwd: root, windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'],
    env: { ...process.env, ATLAS_ADVISOR_ENABLED: '0', ATLAS_WORKSPACE_DIR: directory, ATLAS_WORKSPACE_AI: gateway ? '1' : '0',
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

// Both UI flows must use their own history, stay on loopback and report script errors.
export async function withLocalPage(browser, url, viewport, timeout, check) {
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
    page.setDefaultTimeout(timeout)
    page.on('pageerror', () => errors++)
    await check(page)
    assert.equal(external, 0, 'Unexpected request outside the local workspace')
    assert.equal(errors, 0, 'Unexpected browser-side JavaScript errors')
  } catch (err) {
    // Playwright navigation diagnostics can contain the private loopback URL.
    throw new Error(err.message.replaceAll(url.origin, '[loopback]').replaceAll(url.pathname.slice(1, -1), '[private]'))
  } finally {
    await context.close()
  }
}
