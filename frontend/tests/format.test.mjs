import test from 'node:test'
import assert from 'node:assert/strict'
import { terminal, title, tone, searchMatches, delta } from '../src/format.mjs'
test('statuses and formatting reflect backend values',()=>{
  assert.equal(terminal('completed'),true)
  assert.equal(terminal('verifying'),false)
  assert.equal(title('fake-reviews'),'Fake Reviews')
  assert.equal(tone('verified'),'good')
  assert.equal(tone('cancelled'),'bad')
})
test('search and reputation changes',()=>{
  assert.equal(searchMatches({owner:'Synthetic Team'},'team'),true)
  assert.equal(searchMatches({owner:'Synthetic Team'},'test'),false)
  assert.equal(delta(50,55),'+5')
  assert.equal(delta(55,50),'-5')
})
