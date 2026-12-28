'use strict'

const byId = id => document.getElementById(id)
const fields = ['length', 'count', 'saved']
const fmt = value => {
  if (value !== 0 && (Math.abs(value) < 1e-6 || Math.abs(value) >= 1e10)) return value.toExponential(5)
  return value.toLocaleString('en-US', { maximumSignificantDigits: 10 })
}

// The drawing is a schematic. Only the Python response sets any measured result.
function assembly(count, length) {
  const pipe = byId('pipe')
  const shown = Math.min(count, 8)
  const width = 612 / shown
  const body = (x, end, radius, fill) =>
    `<path d="M${x} ${-radius} H${end} a14 ${radius} 0 0 0 0 ${radius * 2} H${x} a14 ${radius} 0 0 1 0 ${-radius * 2}Z" fill="${fill}"/>`
  function flange(x, last) {
    let bolts = ''
    for (let index = 0; index < 10; index++) {
      const a = Math.PI * (index + 0.5) / 5
      bolts += `<ellipse cx="${x + 6 + 12 * Math.cos(a)}" cy="${47 * Math.sin(a)}" rx="1.15" ry="3.2" fill="#183a45" stroke="#cfedeb" stroke-width=".65"/>`
    }
    return body(x - 7, x + 6, 54, 'url(#collar)') +
      `<ellipse cx="${x + 6}" rx="14" ry="54" fill="#7d9ca5"/>
       <ellipse cx="${x + 6}" rx="10.2" ry="39" fill="${last ? 'url(#bore)' : '#365663'}"/>
       <path d="M${x-1} -54 a14 54 0 0 0 0 108" fill="none" stroke="#224453" stroke-width="2.5"/>` + bolts
  }
  let drawing = flange(74, false)
  for (let index = 0; index < shown; index++) {
    const x = 74 + width * index
    drawing += body(x + 7, x + width - 7, 36, 'url(#steel)') +
      `<path d="M${x - 3} -23 h${width - 20} M${x - 6} 23 h${width - 22}" stroke="#e0fffc" opacity=".55"/>` +
      flange(x + width, index === shown - 1)
  }
  const compact = window.innerWidth < 600
  const label = count > shown ? '8 of ' + fmt(count) + ' sections' : fmt(count) + ' × ' + fmt(length) + ' m'
  byId('scale').textContent = count > shown ? 'Partial schematic' : 'Schematic'
  pipe.setAttribute('aria-label', label + ', illustrative pipe assembly')
  // All interpolated inputs are validated numeric values or fixed labels.
  pipe.innerHTML = `<defs>
     <linearGradient id="steel" x2="0" y2="1">
      <stop stop-color="#80a8b3"/><stop offset=".14" stop-color="#e0f0f0"/><stop offset=".30" stop-color="#aecad0"/>
      <stop offset=".56" stop-color="#68939f"/><stop offset=".84" stop-color="#2f5969"/><stop offset="1" stop-color="#537e8c"/>
     </linearGradient>
     <linearGradient id="collar" x2="0" y2="1">
      <stop stop-color="#def7f4"/><stop offset=".28" stop-color="#a3cdd1"/><stop offset=".53" stop-color="#72959f"/>
      <stop offset=".83" stop-color="#274853"/><stop offset="1" stop-color="#83aeb4"/>
     </linearGradient>
     <linearGradient id="bore" x2=".25" y2="1">
      <stop stop-color="#102a34"/><stop offset=".72" stop-color="#1b3741"/><stop offset="1" stop-color="#4f7987"/>
     </linearGradient>
    </defs>
    <g transform="translate(0 95) rotate(-4 380 0)">
     <path d="M12 0H748" stroke="#a2d6ce" stroke-dasharray="12 5 2 5" opacity=".7"/>
     <g stroke="#d4ebed" stroke-width="1.05">${drawing}</g>
    </g>
    <g stroke="#83daca" fill="none" stroke-width="1.3">
     <path d="M74 177v21 M686 135v63 M74 189H${compact?213:278} M${compact?547:482} 189H686"/>
     <path d="m88 184-14 5 14 5m584-10 14 5-14 5" fill="#83daca"/>
    </g>
    <text x="380" y="190" text-anchor="middle" dominant-baseline="middle" fill="#b7f6e9"
      font-family="Consolas,monospace" font-size="${compact?26:18}">${label}</text>`
}

let generation = 0
let record
function displayValue(id, value) {
  const field = byId(id)
  field.classList.toggle('long', fmt(value).length > 9)
  const unit = document.createElement('span')
  unit.textContent = ' cm'
  field.replaceChildren(fmt(value).replace('-', '−'), unit)
}
function status(state, title, description) {
  byId('outcome').dataset.state = state
  byId('symbol').setAttribute('href', state === 'checked' ? '#check' : '#hold')
  byId('status').textContent = title
  byId('explain').textContent = description
}
function clear() {
  generation++
  record = null
  byId('download').disabled = true
  byId('details').disabled = true
  byId('details').setAttribute('aria-expanded', 'false')
  byId('evidence').hidden = true
  byId('files').replaceChildren()
  for (const id of ['expected','observed','residual']) byId(id).textContent = '—'
  byId('run').disabled = false
}
function preset(mode) {
  for (const id of ['reset', 'mismatch']) byId(id).setAttribute('aria-pressed', String(mode === id))
}
function render(inputs, result) {
  const good = result.status === 'checked'
  const limit = fmt(result.tolerance)
  for (const key of ['expected','observed','residual']) displayValue(key, result[key])
  const difference = result.residual < 0 ? 'short' : 'over'
  const explanation = good ? 'The issued length is within the ±' + limit + ' cm tolerance.'
    : 'The issued length is ' + fmt(Math.abs(result.residual)) + ' cm ' + difference + '. Check the units and quantity.'
  status(result.status, good ? 'Checks complete' : 'Review on hold', explanation)
  byId('formula').textContent = fmt(inputs.count) + ' × ' + fmt(inputs.length) + ' m × 100 cm/m = ' + fmt(result.expected) + ' cm'
  byId('tolerance').textContent = 'Difference = issued − expected. Allowed difference is ±' + limit + ' cm (0.001% of expected).'
  for (const [name, digest] of Object.entries({...result.files, 'checks.json':result.plan_sha256})) {
    const line = document.createElement('p')
    line.textContent = name + '  ·  ' + digest
    byId('files').append(line)
  }
  record = {sample:'Synthetic pipe length check', inputs, units:{length:'m',saved:'cm'}, result}
  byId('download').disabled = false
  byId('details').disabled = false
}
async function run() {
  if (!byId('form').reportValidity()) return
  clear()
  const requestId = generation
  const inputs = Object.fromEntries(fields.map(id => [id, byId(id).valueAsNumber]))
  assembly(inputs.count, inputs.length)
  status('pending','Checking sample…','Reading the issued quantity.')
  byId('run').disabled = true
  try {
    const response = await fetch('./check', {
      // Permit only the loopback origin, never the session path, in request metadata.
      method:'POST', mode:'same-origin', referrerPolicy:'origin', credentials:'omit', redirect:'error', cache:'no-store',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify(inputs)
    })
    if (!response.ok) throw new Error()
    const result = await response.json()
    if (requestId === generation) render(inputs, result)
  } catch {
    if (requestId === generation) status('hold','Check unavailable','Check your inputs and confirm the local server is running.')
  } finally {
    if (requestId === generation) byId('run').disabled = false
  }
}
function load(mode) {
  byId('length').value = '2.5'
  byId('count').value = '4'
  byId('saved').value = mode === 'mismatch' ? '10' : '1000'
  preset(mode)
  run()
}
for (const id of fields) byId(id).addEventListener('input', () => {
  preset(null)
  clear()
  status('pending','Ready to check','Run the check to verify these measurements.')
  if (byId('count').validity.valid && byId('length').validity.valid) {
    assembly(byId('count').valueAsNumber, byId('length').valueAsNumber)
  } else byId('pipe').replaceChildren()
})
byId('form').addEventListener('submit', event => { event.preventDefault(); run() })
byId('mismatch').onclick = () => load('mismatch')
byId('reset').onclick = byId('restore').onclick = () => load('reset')
byId('details').onclick = () => {
  byId('evidence').hidden = !byId('evidence').hidden
  byId('details').setAttribute('aria-expanded', String(!byId('evidence').hidden))
}
byId('download').onclick = () => {
  if (!record) return
  const download = document.createElement('a')
  download.href = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)],{type:'application/json'}))
  download.download = 'atlas-caliper-sample.json'
  download.click()
  setTimeout(() => URL.revokeObjectURL(download.href), 2000)
}
byId('guide').onclick = () => byId('info').showModal()
byId('dismiss').onclick = () => byId('info').close()
load('reset')
