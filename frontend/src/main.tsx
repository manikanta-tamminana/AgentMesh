import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowDownToLine, ArrowRight, Bot, ChartNoAxesCombined,
  CheckCircle2, ChevronDown, ChevronRight, CircleDot, ClipboardCheck, Fingerprint,
  FlaskConical, Hexagon, LayoutDashboard, ListFilter, Menu, Network, Play,
  RefreshCw, Search, Shield, ShieldAlert, ShieldCheck, Square, Users, X
} from 'lucide-react'
import type { Agent, Attack, EventRecord, MeshState, ReputationEvent, Task } from './types'
import { date, delta, searchMatches, terminal, title, tone } from './format.mjs'
import './styles.css'

const NAV = [
  { id: 'overview', name: 'Overview', icon: LayoutDashboard, subtitle: 'Monitor autonomous collaboration, verification and network activity.' },
  { id: 'agents', name: 'Agent directory', icon: Users, subtitle: 'Inspect identity, capabilities, permissions and earned trust.' },
  { id: 'tasks', name: 'Task workspace', icon: Network, subtitle: 'Launch the reconciliation workflow and observe independent agent decisions.' },
  { id: 'trust', name: 'Trust center', icon: ShieldCheck, subtitle: 'Explore the evidence behind reputation and proof of collaboration.' },
  { id: 'lab', name: 'Attack laboratory', icon: FlaskConical, subtitle: 'Run isolated adversarial scenarios against the live network controls.' },
  { id: 'audit', name: 'Audit & controls', icon: Activity, subtitle: 'Inspect decisions, export evidence and intervene in the local network.' }
] as const
type Page = typeof NAV[number]['id']
type Run = (path: string, label: string, body?: object) => Promise<unknown>

const empty: MeshState = {agents:[],tasks:[],events:[],reputation_events:[],receipts:[],attacks:[],reviews:[],emergency_stop:false}
const ATTACKS = [
 {kind:'impersonation', name:'Identity impersonation', icon:Fingerprint, scenario:'An untrusted agent signs a request while claiming a legitimate agent identity.', expected:'Reject the mismatched signature; preserve the victim’s earned reputation.'},
 {kind:'fake-reviews', name:'Fake reviews', icon:Users, scenario:'Additional test accounts submit positive reviews without an eligible work relationship.', expected:'Reject ineligible reviews and prevent artificial reputation gains.'},
 {kind:'bad-work', name:'Fabricated work', icon:FlaskConical, scenario:'A malicious worker submits a false reconciliation report as completed work.', expected:'Independent verification rejects the result and penalizes the worker.'}
] as const

function newest<T>(items:T[], key:(item:T)=>string) {
  return [...items].sort((a,b)=>key(b).localeCompare(key(a)))
}
function asRecord(value:unknown):Record<string,unknown> {
  return value && typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:{}
}
function currency(cents:unknown) {
  return typeof cents==='number' ? (cents/100).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}) : '—'
}
function ReconciliationSummary({task}:{task:Task}) {
  const result=asRecord(task.result), totals=asRecord(result.totals), verification=asRecord(task.verification)
  const reasons=Array.isArray(verification.reasons)?verification.reasons:[]
  const counts=[['Matched invoices','matched'],['Missing payments','missing'],['Amount mismatches','mismatches'],['Duplicate invoices','duplicate_invoices'],['Duplicate payments','duplicate_transactions'],['Orphan payments','orphan_transactions']]
  return <><div className="evidence-grid"><div><h3>Worker result</h3>{task.result==null?<p className="muted">Not available yet.</p>:<><div className="reconcile-totals">{[['Invoiced','invoiced_cents'],['Paid','paid_cents'],['Difference','difference_cents'],['Orphan amount','orphan_cents']].map(([label,key])=><KeyValue key={key} name={label} value={currency(totals[key])}/>)}</div><div className="reconcile-counts">{counts.map(([label,key])=><div key={key}><strong>{Array.isArray(result[key])?result[key].length:'—'}</strong><small>{label}</small></div>)}</div><JsonView value={task.result} heading="Inspect detailed worker output"/></>}</div><div><h3>Independent verification</h3>{task.verification==null?<p className="muted">Pending execution.</p>:<><Badge value={verification.valid===true?'Verified':verification.valid===false?'Rejected':'Recorded'}/><ul className="verification-reasons">{reasons.map((r,i)=><li key={i}>{String(r)}</li>)}</ul><JsonView value={task.verification} heading="Inspect independently recomputed evidence"/></>}</div></div></>
}
function Badge({value, custom}: {value: unknown; custom?: string}) {
  return <span className={'badge '+(custom ?? tone(value))}><span className="dot"/>{title(value)}</span>
}
function Empty({ children }: {children:React.ReactNode}) {
  return <div className="empty"><CircleDot size={23}/><p>{children}</p></div>
}
function Panel({title:heading, detail, children, action, className=''}: {title:string; detail?:string; children:React.ReactNode; action?:React.ReactNode; className?:string}) {
  return <section className={'panel '+className}><header className="panel-head"><div><h2>{heading}</h2>{detail&&<p>{detail}</p>}</div>{action}</header>{children}</section>
}
function JsonView({value, heading='Raw evidence'}: {value: unknown; heading?: string}) {
  if (value == null) return null
  return <details className="json-view"><summary><ChevronRight size={14}/>{heading}</summary><pre>{JSON.stringify(value,null,2)}</pre></details>
}
function KeyValue({name, value}: {name:string; value:React.ReactNode}) {
  return <div className="key-value"><span>{name}</span><span>{value}</span></div>
}
function HumanValue({value}: {value:unknown}) {
  if (value == null) return <span className="muted">—</span>
  if (typeof value === 'object') return <pre className="inline-json">{JSON.stringify(value,null,2)}</pre>
  return <span>{String(value)}</span>
}
function Score({value}: {value:number}) {
  return <span className="score-wrap"><span className="score">{value}<small>/100</small></span><span className="score-track"><span className={value >= 75 ? 'high' : value >= 45 ? 'medium' : 'low'} style={{width:Math.max(0,Math.min(value,100))+'%'}}/></span></span>
}
function AgentAvatar({id}: {id:string}) {
  return <span className={'agent-avatar '+ (id.includes('bot')||id.includes('bad')||id.includes('imperson')?'warm':'')}><Bot size={19}/></span>
}
function EventList({events, agents, limit}: {events:EventRecord[]; agents:Agent[]; limit?:number}) {
  const getName=(id?:string)=>agents.find(a=>a.id===id)?.name??id
  const sorted=newest(events,e=>e.timestamp)
  return sorted.length ? <div className="event-list">{sorted.slice(0,limit).map((event,i)=><article className="event" key={event.id??i}>
    <span className={'event-icon '+tone(event.type)}>{tone(event.type)==='good'?<CheckCircle2 size={15}/>:tone(event.type)==='bad'?<ShieldAlert size={15}/>:<Activity size={15}/>}</span>
    <div className="event-main"><div className="event-top"><span className="event-type">{title(event.type)}</span><time>{date(event.timestamp)}</time></div>
    <p>{event.message}</p><div className="event-context">{event.agent_id&&<span>{getName(event.agent_id)}</span>}{event.task_id&&<span className="mono">Task {event.task_id}</span>}</div><JsonView value={event.data} heading="Inspect event details"/></div>
  </article>)}</div>:<Empty>No events recorded yet.</Empty>
}
function Overview({state, navigate, run, busy}: {state:MeshState;navigate:(p:Page)=>void;run:Run;busy:string}) {
  const active=state.agents.filter(a=>a.status==='active').length
  const complete=state.tasks.filter(t=>t.status==='completed').length
  const ongoing=state.tasks.filter(t=>!terminal(t.status)).length
  const reputation=state.agents.length ? Math.round(state.agents.reduce((s,a)=>s+a.reputation,0)/state.agents.length):0
  const latest=newest(state.tasks,t=>t.created_at)[0]
  return <>
    <div className="hero"><div><span className="eyebrow"><Network size={15}/> Local agent network</span><h2>Discover. Collaborate.<br/>Verify. Trust.</h2><p>Autonomous agents reconcile synthetic financial records. Every verified outcome builds traceable trust.</p><button className="button primary" onClick={()=>navigate('tasks')}><Play size={16} fill="currentColor"/> Start collaboration <ArrowRight size={16}/></button></div><div className="hero-network" aria-hidden="true"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><span className="node n1"><Bot size={22}/></span><span className="node n2"><ClipboardCheck size={21}/></span><span className="node n3"><ShieldCheck size={21}/></span><span className="node central"><Hexagon size={46}/><Network size={26}/></span><span className="node-label l1">Discover</span><span className="node-label l2">Execute</span><span className="node-label l3">Verify</span></div></div>
    <div className="metrics">
      {[{label:'Registered agents',value:state.agents.length,note:active+' active',icon:Bot},{label:'Verified tasks',value:complete,note:ongoing+' in progress',icon:ClipboardCheck},{label:'Average reputation',value:reputation,note:'Across registered agents',icon:ChartNoAxesCombined},{label:'Attack simulations',value:state.attacks.length,note:'Recorded results',icon:ShieldAlert}].map(m=><div className="metric" key={m.label}><m.icon size={18}/><span>{m.label}</span><strong>{m.value}</strong><small>{m.note}</small></div>)}
    </div>
    <div className="cols overview-cols">
      <Panel title="Agent network" detail="Registered identities, live operational state" action={<button className="text-button" onClick={()=>navigate('agents')}>Directory <ArrowRight size={14}/></button>}>
        <div className="overview-agents">{state.agents.slice(0,8).map(a=><button className="overview-agent" key={a.id} onClick={()=>navigate('agents')}><AgentAvatar id={a.id}/><span className="grow"><strong>{a.name}</strong><small>{a.capabilities.join(' · ')||'No capabilities'}</small></span><span className="overview-score">{a.reputation}</span><Badge value={a.status}/></button>)}</div>
        {!state.agents.length&&<Empty>No registered agents.</Empty>}
      </Panel>
      <Panel title="Live activity" detail="Events from the actual execution engine" action={<button className="text-button" onClick={()=>navigate('audit')}>Audit log <ArrowRight size={14}/></button>}><EventList events={state.events} agents={state.agents} limit={6}/></Panel>
    </div>
    <Panel title="Latest collaboration" detail="Reconciliation workflow" action={<button className="text-button" onClick={()=>navigate('tasks')}>Task workspace <ArrowRight size={14}/></button>}>
      {latest?<div className="latest"><div><strong>{latest.goal}</strong><div className="muted mono">{latest.id}</div></div><Badge value={latest.status}/></div>:<Empty>Launch a reconciliation task to inspect the selected agents and verified output.</Empty>}
    </Panel>
    <div className="control-strip"><div className="control-icon"><ShieldAlert size={20}/></div><div className="grow"><h3>Human oversight</h3><p>{state.emergency_stop?'Emergency stop is active. Resume explicitly to enable new computation.':'Emergency stop cancels active work and blocks new assignments.'}</p></div><button className={'button '+(state.emergency_stop?'secondary':'danger')} disabled={busy==='Emergency stop'||busy==='Resuming network'} onClick={()=>void run(state.emergency_stop?'/api/resume':'/api/emergency-stop',state.emergency_stop?'Resuming network':'Emergency stop')}>{state.emergency_stop?<Play size={16}/>:<Square size={15}/>} {state.emergency_stop?'Resume network':'Emergency stop'}</button></div>
  </>
}
function Agents({state, run, busy}: {state:MeshState;run:Run;busy:string}) {
  const [query,setQuery]=useState(''),[cap,setCap]=useState(''),[selected,setSelected]=useState<string>('')
  const caps=Array.from(new Set(state.agents.flatMap(a=>a.capabilities))).sort()
  const list=state.agents.filter(a=>searchMatches(a,query)&&(!cap||a.capabilities.includes(cap)))
  const agent=list.find(a=>a.id===selected)??list[0]
  return <div className="cols agents-layout">
    <Panel title="Registered agents" detail={list.length+' matching identities'}>
      <div className="filters"><label className="search"><Search size={16}/><input aria-label="Search agents" placeholder="Search agents" value={query} onChange={e=>setQuery(e.target.value)}/></label><label className="select"><ListFilter size={15}/><select aria-label="Filter capability" value={cap} onChange={e=>setCap(e.target.value)}><option value="">All capabilities</option>{caps.map(c=><option key={c} value={c}>{title(c)}</option>)}</select><ChevronDown size={13}/></label></div>
      <div className="agent-list">{list.map(a=><button className={'agent-list-item '+(agent?.id===a.id?'selected':'')} onClick={()=>setSelected(a.id)} key={a.id}><AgentAvatar id={a.id}/><span className="grow"><strong>{a.name}</strong><small>{a.owner}</small><span className="chips">{a.capabilities.slice(0,3).map(c=><span key={c}>{c}</span>)}</span></span><span className="agent-list-end"><Badge value={a.status}/><strong>{a.reputation} <small>rep.</small></strong></span></button>)}</div>
      {!list.length&&<Empty>No agents match those filters.</Empty>}
    </Panel>
    <Panel title="Agent profile" detail="Identity and permissions">
      {agent?<div className="agent-profile"><div className="profile-head"><AgentAvatar id={agent.id}/><div><h3>{agent.name}</h3><span className="mono muted">{agent.id}</span></div><Badge value={agent.status}/></div><p>{agent.description}</p>
      <div className="profile-score"><span>Current reputation</span><Score value={agent.reputation}/></div>
      <div className="stat-pair"><div><strong>{agent.completed_tasks}</strong><span>Verified tasks</span></div><div><strong>{agent.failed_tasks}</strong><span>Failed tasks</span></div></div>
      <KeyValue name="Registered owner" value={agent.owner}/><KeyValue name="Enrolled" value={date(agent.created_at)}/><KeyValue name="Public key fingerprint" value={<code>{agent.fingerprint}</code>}/><JsonView value={agent.public_key} heading="Public key"/>
      <h4>Capabilities</h4><div className="chips">{agent.capabilities.map(c=><span key={c}>{c}</span>)}</div><h4>Authorized permissions</h4><div className="chips permissions">{agent.permissions.map(p=><span key={p}><Shield size={12}/>{p}</span>)}</div>
      <JsonView value={agent.history} heading="Verification history"/>
      <button className={'button '+(agent.status==='stopped'?'secondary':'danger-outline')} disabled={busy==='Stopping agent'||busy==='Resuming agent'} onClick={()=>void run('/api/agents/'+encodeURIComponent(agent.id)+(agent.status==='stopped'?'/resume':'/stop'),agent.status==='stopped'?'Resuming agent':'Stopping agent')}>{agent.status==='stopped'?<Play size={16}/>:<Square size={15}/>} {agent.status==='stopped'?'Resume agent':'Stop agent'}</button>
      <h4>Reputation history</h4><ReputationList events={state.reputation_events.filter(r=>r.agent_id===agent.id)} agents={state.agents}/>
      </div>:<Empty>Select a registered identity.</Empty>}
    </Panel>
  </div>
}
const stages=['queued','discovery','assigned','executing','verifying','completed']
function TaskWorkspace({state,run,busy}: {state:MeshState;run:Run;busy:string}) {
  const [selected,setSelected]=useState('')
  const task=state.tasks.find(t=>t.id===selected)??newest(state.tasks,t=>t.created_at)[0]
  const selectTeam=(id:string)=>state.agents.find(a=>a.id===id)
  const start=async()=>{const result=await run('/api/tasks','Starting reconciliation',{});if(result&&typeof result==='object'&&'id' in result)setSelected(String(result.id))}
  const stageIndex=task?stages.indexOf(task.status):-1
  return <>
   <div className="task-launch"><div><span className="eyebrow"><ClipboardCheck size={15}/> Workflow</span><h2>Invoice reconciliation</h2><p>Coordinator, analyst and independent verifier compare synthetic invoices and payments, uncover discrepancies and settle trust only after verification.</p></div><button className="button primary" onClick={()=>void start()} disabled={!!busy||state.emergency_stop}><Play size={16} fill="currentColor"/> Launch task</button></div>
   <div className="cols task-layout">
    <Panel title="Task history" detail={state.tasks.length+' executions'}>
      {state.tasks.length?<div className="task-list">{newest(state.tasks,t=>t.created_at).map(t=><button className={'task-row '+(task?.id===t.id?'selected':'')} key={t.id} onClick={()=>setSelected(t.id)}><span><strong>{t.goal}</strong><small className="mono">{t.id}</small><small>{date(t.created_at)}</small></span><Badge value={t.status}/></button>)}</div>:<Empty>No tasks yet. Launch the demo workflow.</Empty>}
    </Panel>
    {task?<div className="stack">
      <Panel title="Execution status" detail={task.id} action={<div className="actions"><Badge value={task.status}/>{!terminal(task.status)&&<button disabled={busy==='Cancelling task'} className="button danger-outline small" onClick={()=>void run('/api/tasks/'+encodeURIComponent(task.id)+'/cancel','Cancelling task')}><Square size={14}/> Cancel task</button>}</div>}>
        <div className="stepper">{stages.map((s,i)=><div className={'step '+(stageIndex>i||task.status==='completed'?'done':stageIndex===i?'current':'')} key={s}><span>{stageIndex>i||task.status==='completed'?<CheckCircle2 size={17}/>:i+1}</span><small>{title(s)}</small></div>)}</div>
        {['failed','cancelled'].includes(task.status)&&<p className="task-alert" role="status">Execution {task.status}. Inspect the evidence below for details.</p>}
        <div className="team">{Object.entries(task.team??{}).map(([role,id])=>{const a=selectTeam(id);return <div className="team-member" key={role}><AgentAvatar id={id}/><div><small>{title(role)}</small><strong>{a?.name??id}</strong></div><ShieldCheck className="team-shield" size={17}/></div>})}</div>
        {!Object.keys(task.team??{}).length&&<Empty>The network has not selected a team yet.</Empty>}
      </Panel>
      <Panel title="Discovery decisions" detail="Capability, permissions, status and reputation eligibility">
        {Object.keys(task.discovery??{}).length?Object.entries(task.discovery??{}).map(([role,candidates])=><div className="discovery" key={role}><h3>{title(role)} selection</h3><div className="table-scroll"><table><thead><tr><th>Candidate</th><th>Score</th><th>Decision & reason</th></tr></thead><tbody>{candidates.map(c=><tr key={c.agent_id}><td><strong>{selectTeam(c.agent_id)?.name??c.agent_id}</strong></td><td>{c.score??'—'}</td><td><Badge value={c.selected?'Selected':c.eligible?'Eligible':'Rejected'} custom={c.selected?'good':c.eligible?'neutral':'bad'}/><small className="reason">{Array.isArray(c.reasons)?c.reasons.join('; '):c.reasons}</small></td></tr>)}</tbody></table></div></div>):<Empty>Discovery decisions will appear as they occur.</Empty>}
      </Panel>
      <Panel title="Reconciliation evidence" detail="Input, independently checked output and verification">
        <ReconciliationSummary task={task}/>
        <JsonView value={task.dataset} heading="Inspect source invoices and transactions"/>
        {task.receipt_id&&<KeyValue name="Collaboration receipt" value={<code>{task.receipt_id}</code>}/>}
        {task.status==='completed'&&<div className="controls-review"><p className="muted">Test an eligible signed coordinator review for this completed task.</p><button className="button secondary small" disabled={!!busy||state.emergency_stop||!!state.reviews?.some(r=>r.task_id===task.id)} onClick={()=>void run('/api/tasks/'+encodeURIComponent(task.id)+'/demo-review','Submitting eligible review')}>{state.reviews?.some(r=>r.task_id===task.id)?'Review recorded':'Submit eligible review'}</button></div>}
      </Panel>
      <Panel title="Execution timeline" detail="Recorded agent messages and decisions"><EventList events={task.timeline??state.events.filter(e=>e.task_id===task.id)} agents={state.agents}/></Panel>
     </div>:<Panel title="Workflow inspector"><Empty>Start a task to see the selected team, data and verification result here.</Empty></Panel>}
   </div>
  </>
}
function ReputationList({events,agents}:{events:ReputationEvent[];agents:Agent[]}) {
  return events.length?<div className="reputation-list">{newest(events,r=>r.timestamp).map((r,i)=><article key={r.id??i} className="reputation-row"><div className={'rep-delta '+(r.after>r.before?'good':r.after<r.before?'bad':'')}>{delta(r.before,r.after)}</div><div className="grow"><strong>{agents.find(a=>a.id===r.agent_id)?.name??r.agent_id}</strong><p>{r.reason}</p><small>{date(r.timestamp)}{r.task_id?' · '+r.task_id:''}</small></div><span className="rep-values">{r.before}<ArrowRight size={13}/><b>{r.after}</b></span></article>)}</div>:<Empty>No reputation changes recorded.</Empty>
}
function download(value:unknown, filename:string) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}))
  const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function ReceiptCard({receipt,index}:{receipt:MeshState['receipts'][number];index:number}) {
  const [result,setResult]=useState<Record<string,unknown>|null>(null)
  const [loading,setLoading]=useState(false),[error,setError]=useState('')
  const id=String(receipt.id??receipt.task_id??'')
  const verify=async()=>{
    setLoading(true);setError('');setResult(null)
    try {
      const response=await fetch('/api/receipts/'+encodeURIComponent(id)+'/verify')
      const data=await response.json()
      if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Receipt verification failed')
      setResult(asRecord(data))
    } catch(e) {setError(e instanceof Error?e.message:String(e))}
    finally {setLoading(false)}
  }
  return <article className="receipt"><div className="receipt-title"><ShieldCheck size={21}/><strong>{id||'Receipt'}</strong><Badge value={receipt.status??receipt.final_status??'Recorded'}/></div>
    <JsonView value={receipt} heading="Inspect receipt, hashes and signatures"/>
    <div className="receipt-actions"><button className="button secondary small" disabled={loading||!id} onClick={()=>void verify()}><ShieldCheck size={14}/>{loading?'Verifying…':'Verify receipt'}</button><button className="text-button" onClick={()=>download(receipt,'agentmesh-receipt-'+index+'.json')}><ArrowDownToLine size={14}/> Download receipt</button></div>
    {result&&<div className="receipt-result" role="status"><Badge value={result.valid===true?'Receipt verified':'Receipt invalid'}/><ul className="verification-reasons">{Array.isArray(result.reasons)&&result.reasons.map((reason,i)=><li key={i}>{String(reason)}</li>)}</ul><JsonView value={result} heading="Receipt integrity check details"/></div>}
    {error&&<p className="receipt-error" role="alert">{error}</p>}
  </article>
}
function Trust({state}:{state:MeshState}) {
  const [filter,setFilter]=useState('')
  const ranked=[...state.agents].sort((a,b)=>b.reputation-a.reputation||a.id.localeCompare(b.id))
  return <>
    <div className="cols"><Panel title="Reputation leaderboard" detail="Server-computed scores and verified work"><div className="leaderboard">{ranked.map((a,i)=><div className="leader-row" key={a.id}><span className="rank">{i+1}</span><AgentAvatar id={a.id}/><div className="grow"><strong>{a.name}</strong><small>{a.completed_tasks} verified · {a.failed_tasks} failed</small></div><Score value={a.reputation}/></div>)}</div>{!ranked.length&&<Empty>No agents registered.</Empty>}</Panel>
    <Panel title="Trust event ledger" detail="Every scored change with recorded justification" action={<label className="select"><select aria-label="Filter reputation events" value={filter} onChange={e=>setFilter(e.target.value)}><option value="">All agents</option>{state.agents.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select><ChevronDown size={13}/></label>}><ReputationList events={state.reputation_events.filter(r=>!filter||r.agent_id===filter)} agents={state.agents}/></Panel></div>
    <Panel title="Proof of Collaboration" detail="Machine-readable evidence for settled work" action={<button className="button secondary small" disabled={!state.receipts.length} onClick={()=>download(state.receipts,'agentmesh-receipts.json')}><ArrowDownToLine size={15}/> Export receipts</button>}>
      {state.receipts.length?<div className="receipt-grid">{state.receipts.map((r,i)=><ReceiptCard receipt={r} index={i} key={String(r.id??r.task_id??i)}/>)}</div>:<Empty>Verified task receipts will appear after settlement.</Empty>}
    </Panel>
    <Panel title="Review records" detail="Authenticated reviews processed by the network"><JsonView value={state.reviews??[]} heading={'Inspect review records ('+(state.reviews??[]).length+')'}/></Panel>
  </>
}
function AttackResult({attack,agents}:{attack:Attack;agents:Agent[]}) {
  const name=(id?:string)=>agents.find(a=>a.id===id)?.name??id
  const evidence=asRecord(attack.evidence)
  const reviewers=Array.isArray(evidence.reviewers)?evidence.reviewers.map(asRecord):[]
  const subject=attack.kind.replace(/_/g,'-')==='fake-reviews'?'Target':'Actor'
  const targetBefore=evidence.target_before, targetAfter=evidence.target_after
  return <article className="attack-result"><div className="result-head"><span className="muted">{date(attack.timestamp)}</span><Badge value={attack.status}/></div>
    {attack.attacker_id&&<KeyValue name="Actor" value={name(attack.attacker_id)}/>}
    {attack.target_id&&<KeyValue name="Target" value={name(attack.target_id)}/>}
    <h4>Attempt</h4><HumanValue value={attack.attempt}/><h4>Actual response</h4><HumanValue value={attack.response}/>
    <div className="before-after"><div><small>{subject} reputation before</small><HumanValue value={attack.before}/></div><ArrowRight size={20}/><div><small>{subject} reputation after</small><HumanValue value={attack.after}/></div></div>
    {subject==='Actor'&&targetBefore!=null&&<KeyValue name="Target reputation" value={<span>{String(targetBefore)} → {String(targetAfter)}</span>}/>}
    {reviewers.length>0&&<div className="reviewer-effects"><h4>Review bot reputation</h4>{reviewers.map((r,i)=><div className="reviewer-effect" key={i}><strong>{name(String(r.agent_id))}</strong><span>{String(r.before)} → {String(r.after)}</span><Badge value={r.rejected?'Rejected':'Accepted'}/></div>)}</div>}
    <JsonView value={attack.evidence} heading="Inspect attack evidence"/>
  </article>
}
function Lab({state,run,busy}:{state:MeshState;run:Run;busy:string}) {
  const [open,setOpen]=useState<string|null>(null)
  return <>
    <div className="lab-notice"><Shield size={23}/><div><strong>Isolated test environment</strong><p>All attacks exercise the same local security and verification paths used by ordinary agents. Synthetic identities only.</p></div></div>
    <div className="attack-grid">{ATTACKS.map(a=>{const latest=newest(state.attacks,r=>r.timestamp).find(r=>r.kind.replace(/_/g,'-')===a.kind);return <section className="panel attack-card" key={a.kind}><div className="attack-symbol"><a.icon size={25}/></div><h2>{a.name}</h2><p>{a.scenario}</p><div className="expected"><span>Expected defense</span><p>{a.expected}</p></div><button className="button secondary" disabled={!!busy||state.emergency_stop} onClick={()=>{setOpen(a.kind);void run('/api/attacks/'+a.kind,'Running '+a.name)}}><FlaskConical size={15}/> {busy==='Running '+a.name?'Executing…':'Run simulation'}</button>{latest?<AttackResult attack={latest} agents={state.agents}/>:<div className="attack-pending">{open===a.kind&&busy?'Waiting for execution evidence…':'Not yet executed'}</div>}</section>})}</div>
    <Panel title="Attack history" detail="Actual recorded outcomes" action={<button className="button secondary small" disabled={!state.attacks.length} onClick={()=>download(state.attacks,'agentmesh-attack-evidence.json')}><ArrowDownToLine size={15}/> Export results</button>}>
      {state.attacks.length?<div className="stack attack-history">{newest(state.attacks,r=>r.timestamp).map(a=><details key={a.id} className="history-item"><summary><span>{title(a.kind)}</span><span className="muted">{date(a.timestamp)}</span><Badge value={a.status}/><ChevronDown size={15}/></summary><AttackResult attack={a} agents={state.agents}/></details>)}</div>:<Empty>Run a simulation to collect attack evidence.</Empty>}
    </Panel>
  </>
}
function Audit({state,run,busy}:{state:MeshState;run:Run;busy:string}) {
  const [query,setQuery]=useState(''),[type,setType]=useState('')
  const events=state.events.filter(e=>searchMatches(e,query)&&(!type||e.type===type))
  const types=Array.from(new Set(state.events.map(e=>e.type))).sort()
  return <>
    <Panel title="Network controls" detail="Human intervention supersedes autonomous decisions">
      <div className="control-grid"><div><ShieldAlert size={24}/><h3>Emergency stop</h3><p>Cancels active tasks and prevents new work when engaged.</p><Badge value={state.emergency_stop?'Stopped':'Active'}/><button className={'button '+(state.emergency_stop?'secondary':'danger')} disabled={busy==='Emergency stop'||busy==='Resuming network'} onClick={()=>void run(state.emergency_stop?'/api/resume':'/api/emergency-stop',state.emergency_stop?'Resuming network':'Emergency stop')}>{state.emergency_stop?<Play size={15}/>:<Square size={15}/>} {state.emergency_stop?'Resume network':'Emergency stop'}</button></div>
      <div><Bot size={24}/><h3>Individual agents</h3><p>Stop or resume each registered participant.</p><div className="control-agent-list">{state.agents.map(a=><div key={a.id}><strong>{a.name}</strong><button className="button secondary small" disabled={busy==='Stopping agent'||busy==='Resuming agent'} onClick={()=>void run('/api/agents/'+encodeURIComponent(a.id)+(a.status==='stopped'?'/resume':'/stop'),a.status==='stopped'?'Resuming agent':'Stopping agent')}>{a.status==='stopped'?'Resume':'Stop'}</button></div>)}</div></div>
      <div><RefreshCw size={24}/><h3>Reset local demo</h3><p>Discard local demo tasks and trust history, then recreate synthetic identities.</p><button disabled={!!busy} className="button danger-outline" onClick={()=>{if(window.confirm('Reset all synthetic local demo state? Existing tasks and evidence will be lost.'))void run('/api/reset','Resetting local demo')}}><RefreshCw size={15}/> Reset demo</button></div></div>
    </Panel>
    <Panel title="Audit trail" detail={events.length+' matching events'} action={<button className="button secondary small" disabled={!state.events.length} onClick={()=>download(state,'agentmesh-audit-export.json')}><ArrowDownToLine size={15}/> Export evidence</button>}>
      <div className="filters"><label className="search"><Search size={16}/><input aria-label="Search audit events" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search messages, task IDs or event types"/></label><label className="select"><ListFilter size={15}/><select aria-label="Filter event type" value={type} onChange={e=>setType(e.target.value)}><option value="">All event types</option>{types.map(t=><option key={t} value={t}>{title(t)}</option>)}</select><ChevronDown size={13}/></label></div><EventList events={events} agents={state.agents}/>
    </Panel>
  </>
}
function App() {
  const [page,setPage]=useState<Page>('overview'), [state,setState]=useState<MeshState>(empty), [connected,setConnected]=useState(false), [initial,setInitial]=useState(true), [error,setError]=useState(''), [busy,setBusy]=useState(''), [mobileMenu,setMobileMenu]=useState(false)
  const refresh=useCallback(async()=>{try{const response=await fetch('/api/state',{cache:'no-store'});if(!response.ok)throw new Error('Backend returned '+response.status);const data=await response.json();setState({...empty,...data});setConnected(true);setInitial(false)}catch(e){setConnected(false);setInitial(false)}},[])
  useEffect(()=>{void refresh();const t=setInterval(()=>void refresh(),650);return()=>clearInterval(t)},[refresh])
  const run:Run=async(path,label,body)=>{setBusy(label);setError('');try{const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});const data=await response.json().catch(()=>null);if(!response.ok)throw new Error(typeof data?.detail==='string'?data.detail:JSON.stringify(data?.detail??'HTTP '+response.status));await refresh();return data}catch(e){setError(e instanceof Error?e.message:String(e));return undefined}finally{setBusy('')}}
  const navigate=(p:Page)=>{setPage(p);setMobileMenu(false);window.scrollTo({top:0})}
  const current=useMemo(()=>NAV.find(n=>n.id===page)!,[page])
  return <div className="shell">
    <a className="skip-link" href="#main">Skip to content</a>
    {mobileMenu&&<button className="backdrop" aria-label="Close menu" onClick={()=>setMobileMenu(false)}/>}
    <aside className={'sidebar '+(mobileMenu?'open':'')}><button className="brand" onClick={()=>navigate('overview')}><span className="logo"><Network size={22}/></span><span><strong>Agent<span>Mesh</span></strong><small>Network console</small></span></button><nav aria-label="Main navigation">{NAV.map(n=><button key={n.id} className={'nav-link '+(page===n.id?'active':'')} aria-current={page===n.id?'page':undefined} onClick={()=>navigate(n.id)}><n.icon size={19}/><span>{n.name}</span>{page===n.id&&<ChevronRight size={15}/>}</button>)}</nav>
      <div className="sidebar-bottom"><div className="sandbox-info"><ShieldCheck size={18}/><div><strong>Local sandbox</strong><p>Synthetic data · No external services</p></div></div><div className="connection"><span className={'status-light '+(connected?'online':'offline')}/>{connected?'Backend connected':'Backend disconnected'}</div></div>
    </aside>
    <main id="main" className="main"><header className="topbar"><div className="breadcrumbs"><button className="icon-button mobile-toggle" aria-label="Open menu" onClick={()=>setMobileMenu(true)}><Menu size={22}/></button><span>AgentMesh</span><ChevronRight size={14}/><strong>{current.name}</strong></div><div className="top-actions"><span className={'status-tag '+(state.emergency_stop?'stopped':!connected?'disconnected':'')}><span className="dot"/>{state.emergency_stop?'Emergency stopped':connected?'Network online':'Disconnected'}</span><button className="icon-button" aria-label="Refresh data" title="Refresh data" onClick={()=>void refresh()}><RefreshCw size={18}/></button></div></header>
    <div className="content"><div className="page-heading"><div><h1>{current.name}</h1><p>{current.subtitle}</p></div>{busy&&<span className="busy" role="status"><RefreshCw size={15}/>{busy}…</span>}</div>
    {!connected&&!initial&&<div className="alert" role="alert"><ShieldAlert size={20}/><div><strong>Backend connection unavailable</strong><p>Start the local API on port 8000. The console will reconnect automatically.</p></div><button className="button secondary small" onClick={()=>void refresh()}>Retry</button></div>}
    {error&&<div className="alert" role="alert"><ShieldAlert size={20}/><span className="grow">{error}</span><button className="icon-button" aria-label="Dismiss error" onClick={()=>setError('')}><X size={18}/></button></div>}
    {initial?<div className="loading"><RefreshCw size={26}/><p>Connecting to AgentMesh…</p></div>:page==='overview'?<Overview state={state} navigate={navigate} run={run} busy={busy}/>:page==='agents'?<Agents state={state} run={run} busy={busy}/>:page==='tasks'?<TaskWorkspace state={state} run={run} busy={busy}/>:page==='trust'?<Trust state={state}/>:page==='lab'?<Lab state={state} run={run} busy={busy}/>:<Audit state={state} run={run} busy={busy}/>}
    <footer>AgentMesh <span>·</span> Local synthetic network <span>·</span> Data refreshed from the backend</footer></div>
    </main>
  </div>
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>)
