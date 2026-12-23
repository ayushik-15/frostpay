export const GENESIS = '0'.repeat(64)
export const SPEC = 'SHA-256(chamber_id|epoch|seq|ts|temp(1dp)|humidity(1dp)|door_open(0/1)|mains_ok(0/1)|prev_hash)'

async function sha256(text) {
  const digest = await window.crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

export async function verifyChain(chamber, readings, edits) {
  const rows = [...readings].sort((a, b) => a.seq - b.seq)
  const out = []
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i]
    const before = rows[i - 1]
    const linked = before ? r.seq === before.seq + 1 && r.prev_hash === before.hash : r.seq === 1 && r.prev_hash === GENESIS
    // carry the recomputed hash forward so an edit breaks every later row; real gaps restart from the stored value
    const prev = r.seq === 1 ? GENESIS : before && linked ? out[i - 1].computed : r.prev_hash
    const temp = edits[r.seq] ?? r.temp
    const computed = await sha256([chamber, r.epoch, r.seq, r.ts, Number(temp).toFixed(1), Number(r.humidity).toFixed(1),
      r.door_open ? 1 : 0, r.mains_ok ? 1 : 0, prev].join('|'))
    out.push({ ...r, temp, linked, computed, ok: computed === r.hash })
  }
  return out
}
