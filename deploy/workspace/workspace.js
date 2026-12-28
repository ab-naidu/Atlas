import { showBench } from './bench.js'
import { pipeline } from './diagram.js'
import { roles, createAgentMap } from './agents.js'

const byId = id => document.getElementById(id)
const icon = id => `<svg class="icon" aria-hidden="true"><use href="#${id}"/></svg>`
const esc = v => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c])
const num = value => Number(value).toLocaleString('en-US', {maximumSignificantDigits: 13})
const money = usage => '$' + usage.usd.toFixed(usage.usd ? 6 : 2) + (usage.incomplete ? ' + unknown' : '')
const date = value => new Date(value).toLocaleString([], {dateStyle:'medium',timeStyle:'short'})
const plural = (n, word, many = word + 's') => n + ' ' + (n === 1 ? word : many)
const size = n => n < 1024 ? n + ' B' : n < 1048576 ? (n/1024).toFixed(1) + ' KB' : (n/1048576).toFixed(1) + ' MB'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
const refs = Object.fromEntries(['project','brief','model','consent','save','fields','examples','newProject','files','result'].map(k => [k,byId(k)]))
const agentMap = createAgentMap()
const views = ['review','agents','history','bench']
let followCurrent = true
const tabs = {findings:'Findings', activity:'Activity', evidence:'Evidence', downloads:'Downloads'}
let cfg, sample, files = [], busy = false, current, selected = 'findings', past, previousTab
const empty = (title, message) => `<div class="empty">${icon('review')}<h2>${esc(title)}</h2><p>${esc(message)}</p></div>`
function notice(text = '') {
  const el = byId('notice')
  el.textContent = text
  el.hidden = !text
  if (text) el.scrollIntoView({block:'nearest'})
}
async function json(path, body) {
  const response = await fetch('./' + path, body ? {method:'POST', referrerPolicy:'origin',
    headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)} : {})
  const value = await response.json()
  if (!response.ok) throw new Error(value.error === 'Request unavailable'
    ? 'This request is unavailable. Check the file sizes or reopen the latest local address.' : value.error)
  return value
}
function lock(flag) {
  busy = flag
  refs.fields.disabled = refs.examples.disabled = refs.newProject.disabled = flag
  refs.result.setAttribute('aria-busy', String(flag))
}
function clearOutput() {
  notice()
  current = undefined
  refs.result.dataset.status = 'idle'
  refs.result.innerHTML = empty('Ready to review', 'Add your brief and files, then run the review. Open History for previous results.')
}
function renderFiles() {
  byId('sampleBadge').hidden = !sample
  byId('fileList').innerHTML = files.map((f,i) => `<div class="file">
    ${icon(/\.(xlsx|csv)$/i.test(f.name)?'sheet':'doc')}<span>${esc(f.name)}<small>${size(f.size)}</small></span>
    <button type="button" data-remove="${i}" aria-label="Remove ${esc(f.name)}">${icon('close')}</button></div>`).join('')
}
function changeModel() {
  refs.consent.checked = false
  const p = cfg.models.find(m => m.id === refs.model.value)
  byId('provider').hidden = !p
  refs.consent.required = !!p
  if (p) byId('rates').textContent = (p.local ? 'Local model' : 'External model') +
    ' · $' + p.input_rate + ' input / $' + p.output_rate + ' output per million tokens. Estimated ceiling $' +
    p.cap + ' per review. Up to 6 calls. Provider charges can vary.'
}
function loadExample(key) {
  if (busy) return
  const item = cfg.samples[key]
  sample = key
  refs.project.value = item?.name || ''
  refs.brief.value = item?.brief || ''
  files = item ? [new File([item.csv],item.file,{type:'text/csv'})] : []
  refs.files.value = ''
  refs.model.value = 'local'
  refs.save.checked = false
  refs.examples.value = ''
  changeModel()
  clearOutput()
  renderFiles()
  if (item) run()
  else refs.project.focus()
}
function addFiles(list) {
  if (busy || !list.length) return
  const batch = [...(sample ? [] : files), ...list]
  const names = new Set(batch.map(f => f.name.toLowerCase()))
  if (batch.length > 6 || batch.some(f => !f.size || f.size > 8388608) ||
      batch.reduce((s,f) => s+f.size,0) > 12582912) return notice('Choose up to six nonempty files, 8 MiB each and 12 MiB combined.')
  if (names.size !== batch.length || batch.some(f => !/\.(csv|xlsx|pdf|dxf|ifc)$/i.test(f.name)))
    return notice('Choose uniquely named CSV, XLSX, PDF, DXF or IFC files.')
  if (sample && refs.project.value === cfg.samples[sample].name) refs.project.value = list[0].name.split('.').slice(0,-1).join('.').slice(0,90)
  if (sample && refs.brief.value === cfg.samples[sample].brief) refs.brief.value = ''
  sample = ''
  files = batch
  renderFiles()
  clearOutput()
}
async function encodeFile(file) {
  const bytes = new Uint8Array(await file.arrayBuffer())
  let text = ''
  for (let i=0; i<bytes.length; i+=16384) text += String.fromCharCode(...bytes.subarray(i,i+16384))
  return {name:file.name, data:btoa(text)}
}
async function run(parentId) {
  if (busy) return
  if (!files.length) return notice('Choose at least one source file.')
  if (!byId('inputs').reportValidity()) return
  notice()
  lock(true)
  current = undefined
  refs.result.dataset.status = 'running'
  refs.result.innerHTML = empty('Preparing files', 'The activity log will appear here.')
  if (window.innerWidth <= 860 && !byId('reviewPage').classList.contains('opening'))
    refs.result.scrollIntoView({block:'start'})
  let id
  try {
    const payload = {project:refs.project.value,brief:refs.brief.value,model:refs.model.value,
      consent:refs.consent.checked,save:refs.save.checked,files:await Promise.all(files.map(encodeFile))}
    if (parentId) payload.recheck_of = parentId
    id = (await json('jobs',payload)).id
    await follow(id)
  } catch (err) {
    refs.result.dataset.status = 'error'
    refs.result.innerHTML = empty('Review unavailable', id ? 'Check History before starting another review.' : 'Check your inputs and try again.')
    notice(err.message)
  } finally {
    refs.consent.checked = false
    lock(false)
  }
}
async function follow(id) {
  do {
    current = await json('jobs/' + id)
    selected = current.status === 'running' ? 'activity' : 'findings'
    display(refs.result, current, selected)
    if (followCurrent && !byId('agentsPage').hidden) agentMap.show(current, false)
    if (current.status !== 'running') break
    await pause(200)
  } while (true)
}
function path(r,name) {
  return './jobs/' + encodeURIComponent(r.id) + '/' + encodeURIComponent(name)
}
async function recheck() {
  if (busy || !current) return
  const original = current
  lock(true)
  try {
    const response = await fetch(path(original,original.downloads[0]))
    if (!response.ok) throw new Error('Proposal expired. Run the original review again.')
    files = [new File([await response.blob()], 'corrected.csv', {type:'text/csv'})]
    sample = ''
    refs.project.value = original.project.slice(0,77) + ' · Corrected'
    refs.brief.value = original.brief
    refs.save.checked = false
    refs.model.value = 'local'
    changeModel()
    renderFiles()
  } catch (err) { notice(err.message); return }
  finally { lock(false) }
  await run(original.id)
}
function visual(r) {
  const rows = r.checks.filter(c => c.row)
  if (!rows.length) return ''
  const pipe = r.sample === 'pipe' && rows.length === 4
  const first = rows.filter(c => c.unit === rows[0].unit).slice(0,5)
  const scale = Math.max(...first.flatMap(c => [c.expected,c.observed]),1e-12)
  const plot = () => `<div class="chartRows">${first.map(c =>
    `<div><span>${esc(c.label)}</span><svg viewBox="0 0 200 15" preserveAspectRatio="none" aria-hidden="true">
    <rect width="${200*c.observed/scale}" height="6" rx="2" fill="${c.status==='pass'?'#c9e3e9':'#ffc36f'}"/>
    <rect y="9" width="${200*c.expected/scale}" height="6" rx="2" fill="#60cbb9"/></svg>
    <b>${num(c.observed)} / ${num(c.expected)} ${esc(c.unit)}</b></div>`).join('')}</div>`
  return `<div class="blueprint"><div class="spread"><strong>${pipe?'Pipe schedule':'Issued / expected'}</strong>
    <small>${pipe?'Schematic':first.length + ' of ' + rows.length + ' rows'}</small></div>
    ${pipe ? pipeline(rows) : plot()}</div>`
}
function stats(r) {
  return `<div class="usage"><span>${esc(r.model==='local'?'Local checks':r.model)}</span><span>${r.usage.calls} model calls</span>
    ${r.model==='local'?'':`<span>${r.events.filter(e=>e.note).length} notes accepted</span>`}
    <span>${num(r.usage.input + r.usage.output)} tokens</span><span>${money(r.usage)} est.</span>
    ${r.duration_ms!=null?`<span>${num(r.duration_ms/1000)} s</span>`:''}</div>`
}
function activity(r) {
  return stats(r) + `<button class="map-link" data-agents>${icon('network')}Explore the six roles and their handoffs →</button><ol class="timeline">` +
    Object.entries(roles).map(([id,title],i) => {
      const e = r.events.find(event => event.role === id)
      return `<li class="${esc(e?.state || 'pending')}"><i>${e?.state === 'complete'?icon('check'):i+1}</i>
      <div><strong>${title}</strong>
      <small>${e?.finished ? new Date(e.finished).toLocaleTimeString() : e?.state === 'running' ? 'Running' : e?.state === 'error' ? 'Stopped' : 'Pending'}</small>
      <p>${esc(e?.detail || '')}</p>${e?.note?`<p class="note">${e.flag?'Model flag':e.focus?'Model selected verified evidence':'Model note'} · ${esc(e.note)}</p>`:''}
      ${e?.advisory==='stopped'?'<p>Model review stopped. Inspect Findings for the reason.</p>':''}
      ${e?.advisory==='skipped'?'<p>Model skipped. Local checks continued.</p>':''}
      ${e?.tokens?`<small>${num(e.tokens.input)} input · ${num(e.tokens.output)} output tokens</small>`:''}</div></li>`
    }).join('') + '</ol>'
}
const list = items => `<ul>${items.map(text => `<li>${esc(text)}</li>`).join('')}</ul>`
function evidence(r) {
  return `<h3>Original brief</h3><p>${esc(r.brief)}</p><h3>Applied checks</h3>
    ${r.requirements.length ? list(r.requirements) : 'No supported requirements found.'}${list(r.totals)}` +
    r.documents.map(d => `<article><h3>${esc(d.name)}</h3><p>${size(d.bytes)} · ${esc(d.summary)}</p>
    <code>SHA-256 · ${esc(d.sha256)}</code>
    ${(d.tables||[]).map(t=> `<h4>${esc(t.sheet)} · ${plural(t.rows,'row')}</h4>${t.sample.length ?
      `<div class="scroll"><table><thead><tr>${t.columns.slice(0,8).map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead>
      <tbody>${t.sample.map(row=>`<tr>${row.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      <small>Preview limited to four rows and eight columns.</small>`: 'Preview unavailable.'}`).join('')}
    ${d.excerpts.map(x=>`<pre>${esc(x)}</pre>`).join('')}${list(d.warnings)}</article>`).join('') +
    `<p class="subtle">Review ID · ${esc(r.id)} · ${date(r.created)}</p>`
}
function downloadLink(r,file,title,cls='link') {
  return `<a class="${cls}" download href="${esc(path(r,file))}">${icon('download')}${esc(title)}</a>`
}
function downloads(r) {
  return `<h3>Review files</h3><p>Download a ZIP with the report, JSON audit record, check results and any revised CSVs. Original uploads stay out of the package.</p>
    ${downloadLink(r,'review.html','Engineering report · HTML')}${downloadLink(r,'review.json','Audit record · JSON')}
    <h3>Proposed changes</h3>${r.downloads.map(name=>downloadLink(r,name,name)).join('') ||
    '<p>No revised files available. Proposals are kept for this session only.</p>'}
    ${r.repairs.length ? list(r.repairs.map(p=>p.file+' / '+p.sheet+' · row '+p.row+' · '+p.column+' · '+p.before+' → '+p.after+' '+p.unit+(p.proposal?' · '+p.proposal:''))) : ''}
    <p class="subtle">${r.save?'Saved locally for up to 7 days.':'Session only. Download before closing the workspace.'} Downloaded copies are yours to manage.</p>`
}

function findings(r,archive) {
  const bad = r.checks.filter(c => c.status === 'mismatch')
  const ordered = [...bad,...r.checks.filter(c => c.status === 'pass')]
  const first = bad[0]
  const fix = first && r.repairs.find(p=>p.file===first.file && p.sheet===first.sheet && p.row===first.row)
  const canRecheck = !archive && r.downloads.length===1 && r.documents.length===1 &&
    r.documents[0].tables?.length === 1 && !r.documents[0].warnings.length && r.status === 'hold'
  let body = r.issues.length ? `<div class="issues"><strong>Needs human review</strong>${list(r.issues)}</div>` : ''
  if (first) {
    const heading = first.row ? first.label + ' · Row ' + first.row : first.label
    body += `<div class="difference"><div><strong>${esc(heading)}</strong>
      <p>${first.row?'Issued':'Calculated'} <b>${num(first.observed)} ${esc(first.unit)}</b> · ${first.row?'Expected':'Limit'} <b>${num(first.expected)} ${esc(first.unit)}</b></p>
      ${!first.row?'<small>Changing saved totals cannot resolve a design limit.</small>':fix?.verified?'<small>Proposed value verified by recalculation.</small>':''}</div>
      ${canRecheck?`<button class="btn" id="recheck" title="Run local checks on the proposed CSV in a new session-only report">${icon('cycle')}Recheck copy</button>`:''}</div>`
  }
  if (!ordered.length) return body + '<p>No numeric checks completed. Inspect Evidence for source details.</p>'
  body += `<div class="checks"><div class="checkRow labels"><span>Check</span><span>Issued / actual</span><span>Expected / limit</span><span>Result</span></div>
    ${ordered.map(c => `<details><summary class="checkRow"> <span>${icon('down')}${esc(c.label)}</span>
      <span>${num(c.observed)} ${esc(c.unit)}</span><span>${num(c.expected)} ${esc(c.unit)}</span>
      <span><b class="tag ${c.status==='pass'?'pass':'mismatch'}">${c.status==='pass'?'Pass':'Mismatch'}</b></span></summary>
      <p>${esc(c.explanation)} ${c.row?'Tolerance ±'+num(c.tolerance)+' '+esc(c.unit)+'.':''}</p>
    </details>`).join('')}</div>`
  return body + (r.usage.calls ? stats(r) : '')
}
function title(r) {
  const n = r.checks.filter(c => c.status === 'mismatch').length
  return {running:'Review in progress',checked:'Checks passed',hold:n?plural(n,'discrepancy','discrepancies')+' found':'Review on hold',error:'Review incomplete'}[r.status]
}
function display(root,r,tab) {
  const archive = root !== refs.result, prefix = archive ? 'past-' : ''
  const done = r.status !== 'running'
  const ok = r.status === 'checked'
  const verified = r.repairs.filter(x=>x.verified).length
  const detail = done ? r.checks.filter(c=>c.status==='pass').length+' of '+r.checks.length+' checks passed' +
    (verified?' · '+plural(verified,'correction')+' verified':ok?' · Engineer review required':' · Needs review') :
    r.events.filter(e=>e.state==='complete').length + ' of 6 roles complete'
  root.dataset.status = r.status
  const activeTab = document.activeElement?.dataset?.tab
  const origin = r.parent ? `<div class="origin">Rechecked proposed CSV · <button data-original>View original review ${esc(r.parent.id.slice(0,8))}</button></div>` : ''
  root.innerHTML = (done && tab === 'findings' ? visual(r) : '') +
    `<div class="summary"><div class="symbol ${ok?'pass':done?'mismatch':'pending'}">${icon(ok?'check':done?'warn':'cycle')}</div>
    <div role="status"><h2>${esc(title(r))}</h2><p>${esc(detail)}</p></div>
    ${done ? `<a class="btn" download id="${prefix}package" href="${esc(path(r,'package.zip'))}">${icon('download')}Download ZIP</a>`:''}</div>
    ${origin}${r.history_warning?`<p class="issues">${esc(r.history_warning)}</p>`:''}
    <div class="tabs" role="group" aria-label="Report sections">${Object.entries(tabs).map(([key,label]) =>
      `<button data-tab="${key}" id="${prefix}${key}Tab" aria-pressed="${tab===key}" ${done?'':'disabled'}>${label}${key==='activity'?`<span>${r.events.length}</span>`:''}</button>`).join('')}</div>
    <div class="panel" id="${prefix}${tab}">${{findings,activity,evidence,downloads}[tab](r,archive)}</div>`
  if (activeTab) byId(prefix+tab+'Tab').focus({preventScroll:true})
  if (!archive && byId('recheck')) byId('recheck').onclick = recheck
}
async function openPrevious(key) {
  try {
    past = await json('jobs/' + key)
    previousTab = past.status === 'running' ? 'activity':'findings'
    byId('priorTitle').textContent = past.project
    display(byId('archiveReport'),past,previousTab)
    byId('history').hidden = true
    byId('prior').hidden = false
    byId('prior').scrollIntoView({block:'start'})
  } catch (e) {notice(e.message)}
}
async function historyList() {
  byId('prior').hidden = true
  const history = byId('history')
  history.hidden = false
  history.textContent = 'Loading reviews…'
  try {
    const records = await json('history')
    history.innerHTML = records.map((row,i) => `<button class="open-report" data-index="${i}">
      <span><strong>${esc(row.project)}</strong><small>${date(row.created)} · ${row.save?'Saved':'Session'}</small></span>
      <span>${plural(row.checks,'check')} · ${money(row.usage)}<small>${esc(row.model==='local'?'Local checks':row.model)}</small></span>
      <span class="tag ${row.status==='checked'?'pass':row.status==='running'?'pending':'mismatch'}">${esc(titleForSummary(row))}</span>${icon('next')}</button>`).join('')
      || empty('No reviews yet','Run a review to see the results here.')
    for (const el of history.querySelectorAll('button')) el.onclick = () => openPrevious(records[el.dataset.index].id)
  } catch (e) { history.textContent = 'Unable to read history. Check the local archive directory.' }
}
function titleForSummary(row) {
  return {hold:'On hold',checked:'Checked',running:'Running',error:'Incomplete'}[row.status]
}
function navigate(view, archived = false) {
  notice()
  for (const key of views) {
    byId(key+'Page').hidden = key !== view
    if (key===view) byId(key+'Nav').setAttribute('aria-current','page')
    else byId(key+'Nav').removeAttribute('aria-current')
  }
  if (view === 'agents') {
    followCurrent = !archived
    agentMap.show(archived ? past : current)
  }
  window.scrollTo(0,0)
  if (view === 'history') historyList()
  if (view === 'bench') {
    const root = byId('bench')
    root.textContent = 'Reading benchmark evidence…'
    json('bench').then(data => showBench(root,data)).catch(() => {root.textContent = 'Benchmark data unavailable.'})
  }
}
function listen() {
  for (const key of views) byId(key+'Nav').onclick = () => {
    const fromHistory = !byId('historyPage').hidden && !byId('prior').hidden
    navigate(key, key==='agents' && fromHistory)
  }
  byId('exploreAgents').onclick = () => navigate('agents')
  byId('refresh').onclick = byId('back').onclick = historyList
  byId('guide').onclick = () => byId('helpDialog').showModal()
  byId('dismiss').onclick = () => byId('helpDialog').close()
  byId('inputs').onsubmit = e => {e.preventDefault(); run()}
  refs.examples.onchange = () => loadExample(refs.examples.value)
  refs.newProject.onclick = () => loadExample('')
  refs.model.onchange = () => {changeModel();clearOutput()}
  refs.project.oninput = refs.brief.oninput = () => {refs.consent.checked = false; clearOutput()}
  refs.files.onchange = () => {refs.consent.checked = false; addFiles(refs.files.files); refs.files.value = ''}
  byId('fileList').onclick = e => {
    const button = e.target.closest('[data-remove]')
    if (busy || !button) return
    files.splice(Number(button.dataset.remove),1)
    sample = ''
    refs.consent.checked = false
    renderFiles()
    clearOutput()
  }
  const drop = byId('drop')
  document.addEventListener('dragover',e => e.preventDefault())
  document.addEventListener('drop',e => e.preventDefault())
  drop.ondragover = e => {e.preventDefault();drop.classList.add('over')}
  drop.ondragleave = () => drop.classList.remove('over')
  drop.ondrop = e => {e.preventDefault(); drop.classList.remove('over'); refs.consent.checked = false; addFiles(e.dataTransfer.files)}
  for (const root of [refs.result,byId('archiveReport')]) root.onclick = e => {
    if (e.target.closest('[data-agents]')) return navigate('agents', root !== refs.result)
    if (e.target.closest('[data-original]')) {
      const id = (root === refs.result ? current : past).parent.id
      navigate('history')
      openPrevious(id)
      return
    }
    const tab = e.target.closest('[data-tab]')?.dataset.tab
    if (!tab) return
    if (root === refs.result) {selected = tab; display(root,current,selected)}
    else {previousTab = tab; display(root,past,previousTab)}
  }
}
async function start() {
  try {
    cfg = await json('config')
    for (const [key,item] of Object.entries(cfg.samples)) refs.examples.add(new Option(item.name,key))
    for (const p of cfg.models) refs.model.add(new Option(p.local && p.id === 'atlas-caliper-gemma'
      ? 'Gemma 3 4B · Local AI' : p.id + ' · Assisted',p.id))
    listen()
    lock(false)
    if (window.innerWidth <= 860) {
      // Keep the first screen at the project heading, even while the example is checked.
      byId('reviewPage').classList.add('opening')
    }
    loadExample('pipe')
    byId('reviewPage').classList.remove('opening')
  } catch {
    notice('Unable to open the workspace. Restart Atlas and use the new local address.')
  }
}
start()
