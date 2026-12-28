// Shared by the live workspace and the self-contained synthetic walkthrough.
const stages = {
  intake: {
    name: 'Intake', label: 'Register files',
    input: 'Project name, original brief and uploaded files.',
    action: 'Registers each source and computes a SHA-256 fingerprint. On rechecks it also matches the proposal and original brief to their parent review.',
    output: 'The source list and fingerprints stay with the review. Drawing and Spreadsheet each inspect the formats they support.',
    source: 'deploy/workspace_jobs.py',
  },
  drawing: {
    name: 'Drawing', label: 'Read documents',
    input: 'PDF, text DXF and IFC files registered by Intake.',
    action: 'Reads selectable PDF text or a drawing inventory. Dimensions, clashes and code compliance still require an engineer.',
    output: 'Excerpts, inventory counts and warnings enter the shared record. Spreadsheet reads the table files separately.',
    source: 'deploy/workspace_files.py',
  },
  spreadsheet: {
    name: 'Spreadsheet', label: 'Extract rows',
    input: 'CSV and XLSX files registered by Intake.',
    action: 'Extracts sheets, column headings and rows. A limited preview is available in Evidence.',
    output: 'General engineering receives the parsed rows, declared units and import warnings for calculation.',
    source: 'deploy/workspace_files.py',
  },
  general: {
    name: 'General engineering', label: 'Check quantities',
    input: 'The original brief, parsed rows, unit headings and document warnings.',
    action: 'Recalculates totals, converts units and checks supported project limits. A separate conversion verifies proposed corrections.',
    output: 'App receives the affected file, sheet, row, original total and proposed value. A design-limit violation stays open.',
    source: 'deploy/workspace_checks.py',
  },
  app: {
    name: 'App & corrections', label: 'Prepare copies',
    input: 'Source tables and verified changes from General engineering.',
    action: 'Writes eligible changes into a separate CSV and reads it back. Originals stay unchanged. This workspace has no external app writer.',
    output: 'Reviewer sees the change register and outstanding findings. A recheck creates a separate local review linked to the original.',
    source: 'deploy/workspace_report.py',
  },
  reviewer: {
    name: 'Reviewer', label: 'Check findings',
    input: 'Original brief, calculated checks, proposed changes, import warnings and outstanding failures.',
    action: 'Checks the recorded outcomes. Model flags and incomplete assistance can put the final report on hold. A proposal alone cannot clear an original discrepancy.',
    output: 'The operator receives the review record, findings and available downloads. A qualified engineer decides whether the work can be issued.',
    source: 'deploy/workspace_jobs.py',
  }
}
export const roles = Object.fromEntries(Object.entries(stages).map(([key, step]) => [key, step.name]))
const keys = Object.keys(stages)
const get = id => document.getElementById(id)
const portable = !get('agentsNav')
const text = (tag, value, cls) => {
  const node = document.createElement(tag)
  node.textContent = value
  if (cls) node.className = cls
  return node
}
const eventFor = (r, key) => r?.events.find(e => e.role === key)
const amount = (v, u) => Number(v).toLocaleString('en-US',{maximumSignificantDigits:13}) + ' ' + u
function eventLabel(r, key) {
  const step = eventFor(r, key)
  if (!step) return r?.status === 'running' ? 'Waiting' : r ? 'Not reached' : 'Ready'
  if (step.state !== 'complete') return step.state === 'running' ? 'Running' : 'Stopped'
  if (step.advisory === 'stopped') return 'AI stopped'
  if (step.advisory === 'skipped') return 'AI skipped'
  if (key === 'drawing' && !r.documents.some(d => /\.(pdf|dxf|ifc)$/i.test(d.name))) return 'No drawings'
  if (key === 'spreadsheet' && !r.documents.some(d => /\.(csv|xlsx)$/i.test(d.name))) return 'No tables'
  if (key === 'reviewer' && r.status === 'hold') return 'On hold'
  if (step.flag) return 'Flagged'
  return 'Complete'
}

function example(r, key) {
  const box = text('div', '', 'role-example')
  const event = eventFor(r, key)
  if (!event) {
    box.append(text('p', r ? eventLabel(r,key) : 'Run a review to see the evidence for this role.'))
    return box
  }
  const done = event.state === 'complete'
  const mismatch = r.checks.find(c => c.status === 'mismatch')
  const check = mismatch || r.checks[0]
  const issue = done && key === 'general' && mismatch
  if (issue) box.classList.add('has-issue')
  box.append(text('strong', event.detail))
  if (done && key === 'intake') {
    box.append(text('p',r.brief), text('small',r.documents.map(d=>d.name).join(' · ')))
  } else if (done && ['drawing','spreadsheet'].includes(key)) {
    const doc = r.documents.find(d=> /\.(csv|xlsx)$/i.test(d.name) === (key==='spreadsheet'))
    if (doc) {
      box.append(text('p',doc.name))
      const table = doc.tables?.[0]
      if (table) box.append(text('code',table.columns.join(' · ')))
      if (doc.excerpts.length) box.append(text('p',doc.excerpts[0].slice(0,240)))
      if (doc.warnings.length) box.append(text('p',doc.warnings[0]))
    }
  } else if (done && key === 'general' && check) {
    box.append(text('p', check.label + (check.row ? ' · Row ' + check.row : '')))
    const values = text('div','','value-pair')
    for (const [label,n] of [[check.row ? 'Issued':'Actual',check.observed],[check.row ? 'Expected':'Limit',check.expected]]) {
      const value = text('div','')
      value.append(text('small', label),text('b', amount(n,check.unit)))
      values.append(value)
    }
    box.append(values, text('p',check.explanation))
  } else if (done && key === 'app' && r.repairs.length) {
    const change = r.repairs[0]
    box.append(text('p',change.file + ' · Row ' + change.row + ' · ' + change.column),
      text('b',amount(change.before,change.unit) + ' → ' + amount(change.after,change.unit)))
    if (r.downloads?.length) box.append(text('p',(portable ? 'Example output · ' : 'Available in Downloads · ') + r.downloads.join(', ')))
    else box.append(text('p','No revised file is available in this record.'))
  } else if (done && key === 'reviewer') {
    const passed = r.checks.filter(c=>c.status==='pass').length
    box.append(text('p',passed + ' of ' + r.checks.length + ' checks passed · ' + r.issues.length + ' additional issues'))
    if (r.issues.length) box.append(text('p',r.issues[0]))
    if (mismatch) box.append(text('p','Unresolved difference · ' + mismatch.label))
  }
  if (event.note) box.append(text('p',(event.flag ? 'Model flag · ' :
    event.focus ? 'Model selected verified evidence · ' : 'Model note · ') + event.note,'role-note'))
  if (event.tokens) box.append(text('small',event.tokens.input+' input · '+event.tokens.output+' output tokens'))
  return box
}

export function createAgentMap() {
  let report, selected = 'general'
  const flow = get('agentFlow')
  function mode(ple) {
    get('workspaceMode').setAttribute('aria-pressed',String(!ple))
    get('pleMode').setAttribute('aria-pressed',String(ple))
    get('workspaceFlow').hidden = ple
    get('pleFlow').hidden = !ple
  }
  get('workspaceMode').onclick = () => mode(false)
  get('pleMode').onclick = () => mode(true)
  const steps = keys.map((key, i) => {
    const node = document.createElement('button')
    node.type = 'button'
    node.dataset.role = key
    node.setAttribute('aria-controls','roleDetail')
    node.append(text('span','0' + (i+1),'step-no'),text('strong',stages[key].name),
      text('small',stages[key].label),text('span','','step-state'))
    node.onclick = () => {
      selected = key
      inspect()
      if (window.innerWidth <= 700) get('roleDetail').scrollIntoView({block:'nearest'})
    }
    return node
  })
  flow.replaceChildren(...steps)
  function inspect() {
    steps.forEach(node => node.setAttribute('aria-pressed', String(node.dataset.role === selected)))
    const step = stages[selected]
    const title = text('div','','spread')
    title.append(text('h2',step.name),text('span','Role ' + (keys.indexOf(selected)+1) + ' of 6','badge'))
    const dl = text('dl','')
    dl.append(text('dt','Receives'),text('dd',step.input),text('dt','What it does'),text('dd',step.action))
    const pass = text('dl','')
    pass.append(text('dt', selected==='reviewer' ? 'Final handoff' : 'Passes on'),text('dd',step.output))
    const code = text('small','Implementation · ')
    code.append(text('code',step.source))
    get('roleDetail').replaceChildren(title, dl, example(report,selected), pass, code)
  }
  function show(r, reset = true) {
    report = r
    if (reset) mode(false)
    const completed = r?.events.filter(e=>e.state==='complete').length || 0
    const calls = r?.usage.calls || 0
    const local = !r || r.model==='local'
    get('agentRun').textContent = r ? completed+' of 6 complete · '+(local?'Local Python':r.model)+' · '+
      calls + (calls===1?' model call':' model calls') +
      (local ? '' : ' · '+r.events.filter(e=>e.note).length+' notes accepted') : 'Workflow guide · No review selected'
    get('agentSource').textContent = r ? r.project + ' · ' + r.id.slice(0,8) +
      ({running:' · In progress',hold:' · On hold',checked:' · Checks passed',error:' · Incomplete'}[r.status] || '') :
      'Start a review to see which roles handled your files.'
    steps.forEach(node => {
      const label = eventLabel(r,node.dataset.role)
      node.lastElementChild.textContent = label
      node.dataset.state = label
    })
    get('contextRecord').textContent = r ?
      'Review ' + r.id.slice(0,8) + ' links the brief, ' + r.documents.length + ' source file' +
      (r.documents.length===1?'':'s') + ', ' + r.checks.length + ' checks and ' + r.repairs.length +
      ' proposed change' + (r.repairs.length===1?'':'s') + '.' + (r.parent ? ' Original review · ' + r.parent.id.slice(0,8) : '') :
      'The record carries the brief, source fingerprints, parsed evidence, calculations, proposed changes and review events.'
    get('modelContext').textContent = local ?
      'Local checks run in Python. With consent, one model can add up to one note per role. The reviewer’s request omits earlier notes.' :
      'One model receives the brief, limited role evidence and earlier observations. The reviewer’s request omits prior notes. Flags still count in the final decision.'
    get('retention').textContent = portable ? 'This file contains a fixed example. Open Agents in the running workspace to inspect your own reviews.' :
      !r ? 'Saving a report is optional. The next project starts with a new record.' :
      r.save ? (r.status==='running'?'Saving requested when the review finishes.':'This report was saved locally. Previews and proposed files are session-only.') :
      'This report is session-only. Download any files you want to keep before stopping the server.'
    inspect()
  }
  return {show}
}
