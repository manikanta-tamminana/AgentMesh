import test from 'node:test'
import assert from 'node:assert/strict'
import {taskStages,networkLinks,reputationSeries,attackChecks} from '../src/observability.mjs'
const team={coordinator:'c',analyst:'a',verifier:'v'}
const event=(type,i,agent_id)=>({id:i,type,agent_id,task_id:'t',timestamp:new Date(i*1000).toISOString(),message:type})
const events=[event('task.created',1),event('task.discovery',2,'c'),event('task.assigned',3,'c'),event('task.executing',4,'a'),event('task.verifying',5,'a'),event('verification.accepted',6,'v'),event('trust.updated',7,'a'),event('task.completed',8,'c')]
test('stages reflect recorded evidence, including terminal failure and cancellation',()=>{
 assert.equal(taskStages({status:'completed'},events).find(s=>s.id==='completed').status,'completed')
 const rejected=taskStages({status:'failed'},[...events.slice(0,5),event('verification.rejected',6,'v'),event('task.failed',7,'c')])
 assert.equal(rejected.find(s=>s.id==='verifying').status,'rejected')
 assert.equal(rejected.find(s=>s.id==='completed').status,'rejected')
 const cancelled=taskStages({status:'cancelled'},[events[0],event('task.cancelled',2)])
 assert.equal(cancelled.find(s=>s.id==='completed').status,'cancelled')
 assert.equal(cancelled.find(s=>s.id==='executing').status,'waiting')
})
test('network requires recorded relationships, disables active paths on stop and records rejection',()=>{
 const task={id:'t',status:'verifying',team}
 assert.deepEqual(networkLinks([task],[],false),[])
 const active=networkLinks([task],events.slice(0,5),false)
 assert(active.some(l=>l.from==='a'&&l.to==='v'&&l.active))
 assert(networkLinks([task],events.slice(0,5),true).every(l=>!l.active))
 assert(networkLinks([{...task,status:'failed'}],[...events.slice(0,5),event('verification.rejected',6,'v')],false).some(l=>l.from==='v'&&l.to==='c'&&l.rejected&&!l.active))
})
test('reputation chart uses chronological before and after values and selected identities',()=>{
 const changes=[{id:2,agent_id:'a',before:56,after:42,timestamp:'2026-12-28T02:00:00Z'},{id:1,agent_id:'a',before:50,after:56,timestamp:'2026-12-28T01:00:00Z'}]
 const [series]=reputationSeries([{id:'a',reputation:42},{id:'b',reputation:50}],changes,['a'])
 assert.deepEqual(series.points.map(p=>p.value),[50,56,42,42])
 assert.deepEqual(reputationSeries([],changes,['a']),[])
})
test('attack checks expose actual unexpected acceptance and missing evidence',()=>{
 assert.equal(attackChecks({kind:'impersonation',status:'unexpected',response:'accepted',evidence:{}})[1].tone,'bad')
 assert.equal(attackChecks({kind:'fake-reviews',evidence:{reviewers:[{agent_id:'a',rejected:false,reason:'accepted'}]}})[0].tone,'bad')
 assert.equal(attackChecks({kind:'bad-work',evidence:{verification:{valid:false,reasons:['Mismatch']},task_status:'failed'}})[1].value,'Output rejected')
 assert.equal(attackChecks({kind:'bad-work',evidence:{}})[1].value,'Not recorded')
})
