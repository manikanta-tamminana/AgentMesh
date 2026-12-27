export const terminal = status => ['completed','failed','cancelled','canceled','rejected'].includes(status)
export function title(value) {
  return String(value ?? '').replace(/[_-]+/g,' ').replace(/\b\w/g, c=>c.toUpperCase())
}
export function tone(value) {
  const v = String(value ?? '').toLowerCase()
  if (/(fail|reject|cancel|stopped|invalid|denied|error|malicious|unexpected|unverified)/.test(v)) return 'bad'
  if (/(^active$|complete|success|verified|accepted|blocked|mitigated|passed|resumed)/.test(v)) return 'good'
  if (/(queue|execut|assign|discover|pending|verify|progress|warning|running)/.test(v)) return 'warn'
  return 'neutral'
}
export function date(value) {
  if (!value) return '—'
  const parsed = new Date(value)
  return Number.isNaN(parsed.valueOf()) ? String(value) : parsed.toLocaleString([], {month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})
}
export function searchMatches(value, query) {
  return !query || JSON.stringify(value).toLowerCase().includes(query.trim().toLowerCase())
}
export function delta(before, after) {
  const change = Number(after)-Number(before)
  return Number.isFinite(change) ? (change > 0 ? '+' : '') + change : '—'
}
