import React,{useMemo,useRef,useState} from 'react'
import { Activity, ArrowDownToLine, ArrowRight, Bot, Check, ChevronRight, Copy, Crosshair, Fingerprint, Maximize2, Minus, Plus, ShieldCheck, ShieldAlert, Square } from 'lucide-react'
import type { Agent, Attack, EventRecord, MeshState, Task, ReputationEvent } from './types'
import { date, delta, title, terminal } from './format.mjs'
import { taskStages, networkLinks, reputationSeries, attackChecks, record } from './observability.mjs'
import './observability.css'

export function CopyValue({value,label='Copy'}:{value:unknown;label?:string}) {
  const [status,setStatus]=useState('')
  const copy=async()=>{try{await navigator.clipboard.writeText(typeof value==='string'?value:JSON.stringify(value,null,2));setStatus('Copied')}catch{setStatus('Copy unavailable — select the text manually')}}
  return <span className="copy-wrap"><button className="icon-button compact" aria-label={label} title={label} onClick={()=>void copy()}>{status==='Copied'?<Check size={15}/>:<Copy size={15}/>}</button><span role="status" className="copy-status">{status}</span></span>
}
function Evidence({value,label='Inspect evidence'}:{value:unknown;label?:string}) {
  return <details className="obs-evidence"><summary><ChevronRight size={14}/>{label}</summary><pre>{JSON.stringify(value,null,2)}</pre></details>
}
const names=(agents:Agent[],id?:string)=>agents.find(a=>a.id===id)?.name??id??'System'
const colors=['#9eb4ff','#61dce7','#75e6b0','#e8b76e','#ee91a5','#bc9bf9','#f2a9df','#a5c4d8']
function stateTone(s:string){return s==='active'?'live':s==='stopped'?'stopped':'idle'}

export function NetworkGraph({state,onOpenAgent}:{state:MeshState;onOpenAgent:(id:string)=>void}) {
  const [selected,setSelected]=useState(''),[hovered,setHovered]=useState(''),[zoom,setZoom]=useState(1),[pan,setPan]=useState({x:0,y:0}),[list,setList]=useState(false)
  const drag=useRef<{x:number;y:number;px:number;py:number}|null>(null)
  const svg=useRef<SVGSVGElement>(null)
  const links=useMemo(()=>networkLinks(state.tasks,state.events,state.emergency_stop),[state.tasks,state.events,state.emergency_stop])
  const agents=state.agents
  const activeIds=new Set(links.filter(l=>l.active).flatMap(l=>[l.from,l.to]))
  const focused=hovered||selected
  const connected=new Set(links.filter(l=>l.from===focused||l.to===focused).flatMap(l=>[l.from,l.to]))
  const agent=agents.find(a=>a.id===selected)
  const activeTask=state.tasks.find(t=>!terminal(t.status))
  const ordered=[...agents].sort((a,b)=>a.id.localeCompare(b.id))
  const positions=new Map(ordered.map((a,i)=>{const angle=(i/Math.max(ordered.length,1))*Math.PI*2-Math.PI/2;return [a.id,{x:390+Math.cos(angle)*275,y:208+Math.sin(angle)*150}]}))
  const adjust=(amount:number)=>setZoom(s=>Math.max(.65,Math.min(2.5,Math.round((s+amount)*100)/100)))
  const reset=()=>{setZoom(1);setPan({x:0,y:0})}
  const select=(id:string)=>setSelected(id)
  const label=(a:Agent)=>{const t=state.tasks.find(t=>!terminal(t.status)&&Object.values(t.team??{}).includes(a.id));return t?title(t.status):title(a.status)}
  return <div className="network-surface">
    <div className="network-toolbar"><div className="network-legend"><span><i className="legend-dot live"/>Active pathway</span><span><i className="legend-dot history"/>Recorded relation</span><span><i className="legend-dot rejected"/>Rejected verdict</span></div><div className="graph-tools"><button className="button secondary small" onClick={()=>setList(v=>!v)} aria-pressed={list}>{list?'Graph view':'List view'}</button><button className="icon-button compact" aria-label="Zoom out" title="Zoom out" onClick={()=>adjust(-.2)} disabled={zoom<=.65}><Minus size={17}/></button><span aria-live="polite" className="zoom-label">{Math.round(zoom*100)}%</span><button className="icon-button compact" aria-label="Zoom in" title="Zoom in" onClick={()=>adjust(.2)} disabled={zoom>=2.5}><Plus size={17}/></button><button className="icon-button compact" aria-label="Reset graph view" title="Reset graph view" onClick={reset}><Crosshair size={17}/></button></div></div>
    <div className="graph-layout">
    <div className="graph-canvas">
      {list?<div className="graph-list">{agents.map(a=><button key={a.id} className={'network-list-item '+(selected===a.id?'selected':'')} onClick={()=>select(a.id)}><Bot size={19}/><span><strong>{a.name}</strong><small>{a.capabilities.join(' · ')||'No capabilities'}</small></span><span className={stateTone(a.status)}>{label(a)}</span><b>{a.reputation}</b></button>)}</div>:<svg ref={svg} className="network-svg" viewBox="0 0 780 416" aria-label="Agent collaboration network, use arrow keys to pan" tabIndex={0}
      onKeyDown={e=>{if(e.target!==e.currentTarget)return;const move:Record<string,[number,number]>={ArrowLeft:[30,0],ArrowRight:[-30,0],ArrowUp:[0,30],ArrowDown:[0,-30]};if(move[e.key]){e.preventDefault();const [x,y]=move[e.key];setPan(p=>({x:p.x+x,y:p.y+y}))}else if(e.key==='+'||e.key==='=')adjust(.2);else if(e.key==='-')adjust(-.2)}}
      onPointerDown={e=>{if((e.target as Element).closest('[data-node]'))return;drag.current={x:e.clientX,y:e.clientY,px:pan.x,py:pan.y};e.currentTarget.setPointerCapture(e.pointerId)}}
      onPointerMove={e=>{if(!drag.current)return;const d=drag.current,r=svg.current?.getBoundingClientRect();if(r)setPan({x:d.px+(e.clientX-d.x)*780/r.width,y:d.py+(e.clientY-d.y)*416/r.height})}}
      onPointerUp={()=>{drag.current=null}} onPointerCancel={()=>{drag.current=null}}>
        <defs><pattern id="mesh-dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#34435b"/></pattern><marker id="mesh-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10z" fill="#7190ac"/></marker></defs>
        <rect width="780" height="416" fill="url(#mesh-dots)" opacity=".58"/>
        <g transform={`translate(${390+pan.x} ${208+pan.y}) scale(${zoom}) translate(-390 -208)`}>
          <circle cx="390" cy="208" r="105" className="graph-ring"/><circle cx="390" cy="208" r="185" className="graph-ring"/>
          {links.map(l=>{const a=positions.get(l.from),b=positions.get(l.to);if(!a||!b)return null;const dx=b.x-a.x,dy=b.y-a.y,dist=Math.hypot(dx,dy)||1,ux=dx/dist,uy=dy/dist;const path=`M ${a.x+ux*48} ${a.y+uy*27} Q ${(a.x+b.x)/2+uy*20} ${(a.y+b.y)/2-ux*20} ${b.x-ux*48} ${b.y-uy*27}`;return <g key={l.from+'>'+l.to} opacity={focused&&!connected.has(l.from)&&!connected.has(l.to) ? .27 : 1}><path d={path} className={`graph-link ${l.active?'active':''} ${l.rejected?'rejected':''}`} markerEnd="url(#mesh-arrow)"><title>{names(agents,l.from)} → {names(agents,l.to)}: {l.kind}; {l.count} recorded events</title></path>{l.active&&<path d={path} className="graph-packet"/>}</g>})}
          {!links.length&&<text x="390" y="210" className="graph-empty" textAnchor="middle">Launch a task to discover relationships</text>}
          {ordered.map(a=>{const p=positions.get(a.id)!;const current=activeIds.has(a.id);return <g key={a.id} data-node={a.id} className={`graph-node ${a.status==='stopped'?'unavailable':''} ${current?'communicating':''} ${selected===a.id?'chosen':''}`} transform={`translate(${p.x} ${p.y})`} role="button" tabIndex={0} aria-label={`Inspect ${a.name}, ${a.status}, reputation ${a.reputation}`} onClick={()=>select(a.id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(a.id)}}} onMouseEnter={()=>setHovered(a.id)} onMouseLeave={()=>setHovered('')} opacity={focused&&focused!==a.id&&!connected.has(a.id) ? .52 : activeTask&&!current&&!Object.values(activeTask.team??{}).includes(a.id) ? .66 : 1}>
          <rect className="graph-node-body" x="-69" y="-29" width="138" height="62" rx="10"/>
          <circle cx="-54" cy="-12" r="5" className={`graph-node-status ${stateTone(a.status)}`}/><text x="-43" y="-8" className="graph-node-name">{a.name.length>15?a.name.slice(0,14)+'…':a.name}</text><text x="57" y="-8" textAnchor="end" className="graph-node-score">{a.reputation}</text>
          <text x="-54" y="9" className="graph-node-capability">{(a.capabilities[0]??'No capability').length>17?(a.capabilities[0]??'').slice(0,16)+'…':(a.capabilities[0]??'No capability')}</text><text x="-54" y="24" className="graph-node-state">{label(a)}</text><path d="M46 15l5 3 5-3v-8l-5-2-5 2z" className="graph-shield"/><path d="m48 11 2 2 3-4" className="graph-shield"/></g>})}
        </g></svg>}
      <div className="graph-footer"><span>{agents.length} identities · {links.length} observed relationships</span><span>{state.emergency_stop?'Network stopped':activeTask?'Task active':'No active task'}</span></div>
    </div>
    <aside className="network-inspector" aria-label="Selected agent details">{agent?<><div className="inspector-head"><Bot size={22}/><div><strong>{agent.name}</strong><small>{agent.id}</small></div><span className={'inspector-status '+stateTone(agent.status)}>{label(agent)}</span></div><div className="inspector-score"><span>Reputation</span><strong>{agent.reputation}<small>/100</small></strong></div><div className="inspector-track"><span style={{width:Math.max(0,Math.min(100,agent.reputation))+'%'}}/></div><p>{agent.description}</p><div className="inspector-key"><Fingerprint size={14}/><code>{agent.fingerprint}</code><CopyValue value={agent.fingerprint} label="Copy public fingerprint"/></div><div className="inspector-chips">{agent.capabilities.map(c=><span key={c}>{c}</span>)}</div><div className="relationship-list"><strong>Observed relationships</strong>{links.filter(l=>l.from===agent.id||l.to===agent.id).length?links.filter(l=>l.from===agent.id||l.to===agent.id).map(l=><div key={l.from+'>'+l.to}>{names(agents,l.from)} <ArrowRight size={12}/> {names(agents,l.to)}<small>{l.kind} · {l.count}</small></div>):<small>No recorded collaboration yet.</small>}</div><button className="button secondary small" onClick={()=>onOpenAgent(agent.id)}>Full agent profile <ArrowRight size={14}/></button></>:<><Activity size={25}/><h3>Explore the network</h3><p>Select an agent to inspect its identity, reputation and collaboration relationships. Edges appear only after backend events.</p><div className="inspector-tips"><span>Drag background to pan</span><span>Use zoom controls or keyboard +/−</span><span>Choose list view for accessible navigation</span></div></>}</aside>
    </div>
  </div>
}

export function LiveTimeline({task,agents,events}:{task:Task;agents:Agent[];events:EventRecord[]}) {
  const stages=taskStages(task,events)
  const [expanded,setExpanded]=useState<string[]>([])
  const completed=stages.filter(s=>s.evidence.length).length
  const progress=Math.round(completed/stages.length*100)
  return <div className="live-timeline"><div className="timeline-summary"><div><strong>{completed} / {stages.length} stages recorded</strong><span>{title(task.status)} · actual backend events</span></div><div className="stage-progress" role="progressbar" aria-label="Stages with recorded evidence" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100}><span style={{width:progress+'%'}}/></div></div>
    <div className="timeline-stages">{stages.map((s,i)=>{const actor=s.evidence.find(e=>e.agent_id)?.agent_id;const isOpen=expanded.includes(s.id);return <div className={'timeline-stage '+s.status} key={s.id}><button className="timeline-stage-button" aria-expanded={isOpen} disabled={!s.evidence.length} onClick={()=>setExpanded(old=>isOpen?old.filter(x=>x!==s.id):[...old,s.id])}><span className="stage-marker">{s.status==='recorded'||s.status==='completed'?<Check size={16}/>:s.status==='rejected'||s.status==='cancelled'?<Square size={14}/>:i+1}</span><span className="stage-label"><strong>{s.label}</strong><small>{actor?names(agents,actor):s.id==='queued'?'Human':s.evidence.length?'System':'Awaiting evidence'}</small></span><span className={'stage-state '+s.status}>{title(s.status)}</span>{s.evidence.length>0&&<ChevronRight size={16} className={isOpen?'expanded':''}/>}</button>{isOpen&&<div className="stage-events">{s.evidence.map(e=><div className="stage-event" key={e.id}><div><strong>{e.message}</strong><small>{names(agents,e.agent_id)} · {date(e.timestamp)}</small></div><Evidence value={e.data??{type:e.type,id:e.id}} label="Event evidence"/></div>)}</div>}</div>})}</div>
    <div className="agent-progress"><h4>Participant activity</h4>{Object.entries(task.team??{}).map(([role,id])=>{const own=events.filter(e=>e.agent_id===id).sort((a,b)=>a.timestamp.localeCompare(b.timestamp)),last=own.at(-1);return <div key={role}><Bot size={18}/><span><strong>{names(agents,id)}</strong><small>{title(role)}</small></span><span>{last?last.message:'Selected · awaiting activity'}</span></div>})}</div>
  </div>
}

export function AttackChecks({attack}:{attack:Attack}) {
  const checks=attackChecks(attack)
  return checks.length?<div className="attack-checks"><h4>Observed validation checks</h4>{checks.map((c,i)=><div key={i} className={'attack-check '+c.tone}><span>{c.tone==='good'?<ShieldCheck size={16}/>:c.tone==='bad'||c.tone==='warn'?<ShieldAlert size={16}/>:<Activity size={16}/>}</span><div><strong>{title(c.label)}</strong><p>{c.value}</p></div></div>)}</div>:null
}
export function ReputationChart({agents,events}:{agents:Agent[];events:ReputationEvent[]}) {
  const [selected,setSelected]=useState<string[]|null>(null),[eventId,setEventId]=useState<string|number|null>(null)
  const ids=selected??agents.map(a=>a.id)
  const series=reputationSeries(agents,events,ids)
  const chronological=[...events].sort((a,b)=>a.timestamp.localeCompare(b.timestamp))
  const selectedEvent=events.find(e=>e.id===eventId)
  const plotX=(i:number)=>46+i/(chronological.length+1)*680,plotY=(v:number)=>222-Math.min(100,Math.max(0,v))*1.9
  const toggle=(id:string)=>setSelected(old=>{const current=old??agents.map(a=>a.id);return current.includes(id)?current.filter(x=>x!==id):[...current,id]})
  return <div className="reputation-chart"><div className="chart-filters"><button className="button secondary small" onClick={()=>setSelected(null)}>All agents</button>{agents.map((a,i)=><button key={a.id} style={{'--series':colors[i%colors.length]} as React.CSSProperties} className={'chart-agent '+(ids.includes(a.id)?'enabled':'')} aria-pressed={ids.includes(a.id)} onClick={()=>toggle(a.id)}><i/>{a.name}</button>)}</div>
    <div className="chart-shell"><svg viewBox="0 0 750 250" role="group" aria-label="Reputation history by recorded event order"><title>Reputation history from backend events</title>{[0,25,50,75,100].map(v=><g key={v}><line x1="46" y1={plotY(v)} x2="726" y2={plotY(v)} className="chart-grid"/><text x="35" y={plotY(v)+4} textAnchor="end">{v}</text></g>)}{series.map(s=>{const c=colors[agents.findIndex(a=>a.id===s.agent.id)%colors.length];let path='M '+plotX(s.points[0].index)+' '+plotY(s.points[0].value);s.points.slice(1).forEach((p,i)=>{path+=' H '+plotX(p.index)+' V '+plotY(p.value)});return <g key={s.agent.id}><path d={path} fill="none" stroke={c} strokeWidth="2.4" strokeOpacity=".86"/>{s.entries.map(({event,index})=><g role="button" tabIndex={0} key={event.id} aria-label={`${s.agent.name} ${delta(event.before,event.after)}: ${event.reason}`} className="chart-point" onClick={()=>setEventId(event.id)} onFocus={()=>setEventId(event.id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();setEventId(event.id)}}}><circle cx={plotX(index+1)} cy={plotY(event.after)} r="9" fill="transparent"/><circle cx={plotX(index+1)} cy={plotY(event.after)} r={eventId===event.id?6:4} fill={event.after>=event.before?'#6ce6b2':'#ff8e95'} stroke="#0d1119" strokeWidth="1.5"><title>{s.agent.name}: {event.before} → {event.after} · {event.reason}</title></circle></g>)}</g>})}<text x="46" y="245">Initial</text><text x="726" y="245" textAnchor="end">Latest recorded event</text></svg></div>
    {!events.length?<p className="muted">No reputation changes recorded. Lines show current starting scores.</p>:<><p className="muted">Select a point or event to inspect its exact score change.</p><div className="chart-events">{[...chronological].reverse().filter(e=>ids.includes(e.agent_id)).slice(0,16).map(e=><button className={eventId===e.id?'selected':''} key={e.id} onClick={()=>setEventId(e.id)}><span>{names(agents,e.agent_id)}</span><b className={e.after>=e.before?'positive':'negative'}>{delta(e.before,e.after)}</b></button>)}</div></>}
    {selectedEvent&&ids.includes(selectedEvent.agent_id)&&<div className="chart-detail"><strong>{names(agents,selectedEvent.agent_id)} · {selectedEvent.before} → {selectedEvent.after}</strong><p>{selectedEvent.reason}</p><small>{date(selectedEvent.timestamp)}</small><Evidence value={selectedEvent} label="Inspect reputation event"/></div>}
  </div>
}

export function ReceiptDetails({receipt,agents}:{receipt:Record<string,unknown>;agents:Agent[]}) {
  const team=record(receipt.team),verification=record(receipt.verification)
  const events=Array.isArray(receipt.reputation_events)?receipt.reputation_events:[]
  const signatures=Array.isArray(receipt.signatures)?receipt.signatures:[]
  return <div className="receipt-inspect"><div className="receipt-participants">{Object.entries(team).map(([role,id])=><div key={role}><Bot size={16}/><span><strong>{names(agents,String(id))}</strong><small>{title(role)}</small></span></div>)}</div>
    <div className={'receipt-verdict '+(verification.valid===true?'positive':verification.valid===false?'negative':'')}><ShieldCheck size={17}/><span>Recorded task verdict: {verification.valid===true?'Accepted':verification.valid===false?'Rejected':'Not recorded'}</span></div>
    {['input_hash','output_hash','receipt_hash'].map(k=>receipt[k]!=null?<div className="receipt-hash" key={k}><span>{title(k)}</span><code>{String(receipt[k])}</code><CopyValue value={receipt[k]} label={'Copy '+title(k)}/></div>:null)}
    <details className="obs-evidence"><summary><ChevronRight size={14}/> Signatures ({signatures.length})</summary>{signatures.map((s,i)=>{const r=record(s);return <div className="receipt-signature" key={i}><strong>{names(agents,r.agent_id)} · {title(r.action)}</strong><code>{String(r.signature??'')}</code><CopyValue value={r.signature} label={'Copy signature '+(i+1)}/><Evidence value={s} label="Signed payload"/></div>})}</details>
    <details className="obs-evidence"><summary><ChevronRight size={14}/> Reputation events ({events.length})</summary>{events.map((e,i)=>{const r=record(e);return <div className="receipt-event" key={i}><span>{names(agents,r.agent_id)} · {String(r.reason)}</span><b>{String(r.before)} → {String(r.after)}</b></div>})}</details>
  </div>
}
export function EmergencyControl({state,run}:{state:MeshState;run:(path:string,label:string,body?:object)=>Promise<unknown>}) {
  const [confirm,setConfirm]=useState(false),[pending,setPending]=useState(false),[feedback,setFeedback]=useState('')
  const active=state.tasks.filter(t=>!terminal(t.status)).length
  const proceed=async()=>{setConfirm(false);setPending(true);setFeedback('');const stopping=!state.emergency_stop;try{const response=await run(stopping?'/api/emergency-stop':'/api/resume',stopping?'Emergency stop':'Resuming network');setFeedback(response===undefined?'Request failed — inspect the error above.':stopping?'Backend acknowledged the stop request.':'Backend acknowledged the resume request.')}finally{setPending(false)}}
  return <div className="emergency-control"><div className={'emergency-state '+(state.emergency_stop?'stopped':'')}><span className="dot"/>{state.emergency_stop?'Emergency stop engaged':'Network accepting work'}<small>{active} active task{active===1?'':'s'}</small></div>
    {confirm?<div className="emergency-confirm" role="group" aria-label="Confirm emergency stop"><p>Stop all active work and block new assignments? Cancelled tasks cannot resume.</p><div><button className="button danger small" onClick={()=>void proceed()}>Confirm emergency stop</button><button className="button secondary small" onClick={()=>setConfirm(false)}>Keep running</button></div></div>:<button className={'button '+(state.emergency_stop?'secondary':'danger')} disabled={pending} onClick={()=>state.emergency_stop?void proceed():setConfirm(true)}>{pending?<Activity size={16} className="pending-spin"/>:state.emergency_stop?<ArrowRight size={16}/>:<Square size={15}/>} {pending?'Awaiting backend…':state.emergency_stop?'Resume network':'Emergency stop'}</button>}
    {feedback&&<p className="muted" role="status">{feedback}</p>}
  </div>
}
