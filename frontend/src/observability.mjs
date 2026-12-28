/** Pure data projections of the existing backend records. No synthetic events. */
export const STAGES = [
  { id: 'queued', label: 'Initialized', types: ['task.created'] },
  { id: 'discovery', label: 'Discovery & selection', types: ['task.discovery'] },
  { id: 'assigned', label: 'Signed assignment', types: ['task.assigned'] },
  { id: 'executing', label: 'Execution', types: ['task.executing'] },
  { id: 'verifying', label: 'Independent verification', types: ['task.verifying', 'verification.accepted', 'verification.rejected'] },
  { id: 'settlement', label: 'Trust settlement', types: ['trust.updated'] },
  { id: 'completed', label: 'Outcome & receipt', types: ['task.completed', 'task.failed', 'task.cancelled'] },
]
/** @param {import('./types').Task} task @param {import('./types').EventRecord[]} events */
export function taskStages(task, events) {
  const ordered = [...events].sort((a,b)=>a.timestamp.localeCompare(b.timestamp))
  const terminal = ['completed','failed','cancelled'].includes(task.status)
  return STAGES.map(stage=>{
    const evidence = ordered.filter(e=>stage.types.includes(e.type))
    let status = evidence.length ? 'recorded' : 'waiting'
    if (!terminal && task.status===stage.id) status='active'
    if (evidence.some(e=>e.type==='verification.rejected'||e.type==='task.failed')) status='rejected'
    if (evidence.some(e=>e.type==='task.cancelled')) status='cancelled'
    if (stage.id==='completed' && task.status==='completed' && evidence.length) status='completed'
    return {...stage,evidence,status}
  })
}
/** @param {import('./types').Task[]} tasks @param {import('./types').EventRecord[]} events @param {boolean} emergency */
export function networkLinks(tasks, events, emergency) {
  /** @type {{from:string,to:string,kind:string,taskId:string,eventId:string|number,active:boolean,rejected:boolean,timestamp:string}[]} */
  const records=[]
  for (const task of tasks) {
    const team=task.team??{}, c=team.coordinator,a=team.analyst,v=team.verifier
    const timeline=task.timeline??events.filter(e=>e.task_id===task.id)
    const live=!emergency&&!['completed','failed','cancelled'].includes(task.status)
    for (const e of timeline) {
      /** @type {[string|undefined,string|undefined,string,boolean,boolean][]} */
      let pairs=[]
      if (e.type==='task.discovery') pairs=[[c,a,'Selected analyst',task.status==='discovery',false],[c,v,'Selected verifier',task.status==='discovery',false]]
      if (e.type==='task.assigned') pairs=[[c,a,'Signed assignment',task.status==='assigned'||task.status==='executing',false],[c,v,'Signed assignment',task.status==='assigned',false]]
      if (e.type==='task.verifying') pairs=[[a,v,'Signed result',task.status==='verifying',false]]
      if (e.type==='verification.accepted'||e.type==='verification.rejected') pairs=[[v,c,'Independent verdict',false,e.type==='verification.rejected']]
      for (const [from,to,kind,active,rejected] of pairs) {
        if(from&&to&&from!==to) records.push({from,to,kind,taskId:task.id,eventId:e.id,active:live&&active,rejected,timestamp:e.timestamp})
      }
    }
  }
  // Preserve direction; show newest observed event on each directed relationship.
  const links = new Map()
  for(const r of records.sort((a,b)=>a.timestamp.localeCompare(b.timestamp))) {
    const key=r.from+'>'+r.to
    const previous=links.get(key)
    if(!previous||r.active||!previous.active) links.set(key,{...r,count:(previous?.count??0)+1})
    else previous.count++
  }
  return /** @type {Array<(typeof records)[number]&{count:number}>} */ ([...links.values()])
}
/** @param {import('./types').Agent[]} agents @param {import('./types').ReputationEvent[]} events @param {string[]} selected */
export function reputationSeries(agents,events,selected) {
  const ordered=[...events].sort((a,b)=>a.timestamp.localeCompare(b.timestamp))
  return agents.filter(a=>selected.includes(a.id)).map(agent=>{
    const entries=ordered.map((event,index)=>({event,index})).filter(x=>x.event.agent_id===agent.id)
    const baseline=entries[0]?.event.before??agent.reputation
    return {agent,baseline,entries,points:[{index:0,value:baseline},...entries.map(({event,index})=>({index:index+1,value:event.after})),{index:ordered.length+1,value:entries.at(-1)?.event.after??baseline}]}
  })
}
/** @param {unknown} value */
export function record(value) { return value&&typeof value==='object'&&!Array.isArray(value)?/** @type {Record<string,any>} */(value):{} }
/** @param {import('./types').Attack} attack */
export function attackChecks(attack) {
  const e=record(attack.evidence), kind=attack.kind.replace(/_/g,'-')
  const verdict=attack.status==='blocked'?'blocked':attack.status==='unexpected'?'unexpected':attack.status
  if(kind==='impersonation') return [
    {label:'Claimed identity',value:e.claimed_id??'Not recorded',tone:'neutral'},
    {label:'Signature validation',value:String(attack.response??'Not recorded'),tone:verdict==='blocked'?'good':'bad'},
    {label:'Victim protected',value:e.victim_preserved===true?'Reputation preserved':e.victim_preserved===false?'Reputation changed':'Not recorded',tone:e.victim_preserved===true?'good':'neutral'},
  ]
  if(kind==='fake-reviews') return (Array.isArray(e.reviewers)?e.reviewers:[]).map(r=>({label:String(r.agent_id),value:String(r.reason??'No reason recorded'),tone:r.rejected===true?'good':r.rejected===false?'bad':'neutral'}))
  if(kind==='bad-work') {
    const v=record(e.verification)
    return [{label:'Task outcome',value:String(e.task_status??'Not recorded'),tone:e.task_status==='failed'?'good':'neutral'}, {label:'Independent verification',value:v.valid===false?'Output rejected':v.valid===true?'Output accepted':'Not recorded',tone:v.valid===false?'good':v.valid===true?'bad':'neutral'},...(Array.isArray(v.reasons)?v.reasons.map(reason=>({label:'Discrepancy',value:String(reason),tone:'warn'})):[])]
  }
  return []
}
