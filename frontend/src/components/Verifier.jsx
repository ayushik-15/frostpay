import { useEffect, useState } from 'react'
import { usePoll } from '../lib/api.js'
import { SPEC, verifyChain } from '../lib/crypto.js'

const BASE = '/api/chambers/CH-04'

export default function Verifier({ t }) {
  const recent = usePoll(BASE + '/readings?limit=200', 15000)
  const [picked, setPicked] = useState('')
  const chain = usePoll(BASE + '/chain?limit=500' + (picked ? `&epoch=${picked}` : ''), 15000)
  const [edits, setEdits] = useState({})
  const [rows, setRows] = useState([])
  const secure = !!window.crypto?.subtle
  const epochs = [...new Set(recent?.map((r) => r.epoch))].sort((a, b) => b - a)
  const linkedByServer = new Map(recent?.map((r) => [`${r.epoch}-${r.seq}`, r.linked]))

  useEffect(() => {
    let on = true
    if (secure && chain) verifyChain('CH-04', chain.readings, edits).then((v) => on && setRows(v))
    return () => { on = false }
  }, [chain, edits])

  if (!secure) return <div className="card">{t('https')}</div>

  const good = rows.length > 0 && rows.every((r) => r.ok)
  const tamper = () => {
    const r = rows[Math.floor(rows.length / 2)]
    if (r) setEdits({ [r.seq]: (Number(r.temp) - 3).toFixed(1) })
  }

  return (
    <div className="space-y-4">
      <div className="no-print flex flex-wrap items-center gap-2">
        <label className="text-sm">{t('epoch')}
          <select className="input" value={picked || chain?.epoch || ''} onChange={(e) => { setPicked(e.target.value); setEdits({}); setRows([]) }}>
            {epochs.map((e) => <option key={e} value={e}>{e} · {new Date(e * 1000).toLocaleString(t.locale)}</option>)}
          </select>
        </label>
        <button className="btn" onClick={tamper}>{t('tamper')}</button>
        <button className="btn" onClick={() => setEdits({})}>{t('restore')}</button>
        <button className="btn" onClick={() => navigator.clipboard.writeText(SPEC)}>{t('copy')}</button>
        <button className="btn" onClick={() => window.print()}>{t('print')}</button>
      </div>
      <div className="card">
        <h2 className="font-extrabold">{t('cert')} · CH-04</h2>
        <div className={`text-3xl font-extrabold ${good ? 'text-[#059669]' : 'text-[#E11D48]'}`}>{rows.length ? t(good ? 'verified' : 'broken') : t('empty')}</div>
        <p className="text-sm">{t('epoch')}: {chain?.epoch} · {t('count')}: {rows.length} · {new Date().toLocaleString(t.locale)}</p>
        {rows.length > 0 && <p className="font-mono text-xs break-all">{rows[0].hash} → {rows.at(-1).hash}</p>}
        {rows.length > 0 && rows[0].seq !== 1 && <p className="text-[#D97706]">{t('partial')} (#{rows[0].seq})</p>}
        {Object.keys(edits).length > 0 && <p className="text-[#E11D48]">{t('edited')}</p>}
        <p className="text-xs">{t('limit')}</p>
        <p className="font-mono text-xs break-all">{SPEC}</p>
      </div>
      <div className="card overflow-x-auto font-mono text-xs">
        {rows.map((r, i) => (
          <div key={r.seq} className={`border-t border-slate-100 p-2 ${r.ok ? '' : 'bg-rose-50'}`}>
            #{r.seq} · {t('temp')}{' '}
            <input className="w-20 rounded border border-slate-300 px-1" type="number" step="0.1" value={r.temp} onChange={(e) => setEdits({ ...edits, [r.seq]: e.target.value })} />
            {' '}· {r.hash.slice(0, 20)}… · {r.ok ? '✓' : '✗'}
            {(linkedByServer.get(`${r.epoch}-${r.seq}`) === false || (i > 0 && !r.linked)) && <span className="ml-2 text-[#D97706]">{t('gap')}</span>}
            {!r.ok && (
              <div className="break-all">
                <div className="text-[#E11D48]">- {t('expected')} {r.hash}</div>
                <div className="text-[#059669]">+ {t('recomputed')} {r.computed}</div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
