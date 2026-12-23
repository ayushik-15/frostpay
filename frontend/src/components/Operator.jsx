import { useEffect, useState } from 'react'
import { usePoll } from '../lib/api.js'
import { rupees } from '../lib/i18n.js'

const BASE = '/api/chambers/CH-04'

function Chart({ points, t }) {
  const max = Math.max(14, ...points.map((p) => p.temp))
  const min = Math.min(0, ...points.map((p) => p.temp))
  const x = (i) => 30 + (i * 560) / Math.max(1, points.length - 1)
  const y = (v) => 10 + ((max - v) * 180) / (max - min)
  return (
    <svg viewBox="0 0 600 200" className="w-full">
      <line x1="30" x2="590" y1={y(8)} y2={y(8)} stroke="#E11D48" strokeDasharray="6 4" />
      <text x="0" y={y(8) + 4} fontSize="11" fill="#E11D48">8.0°</text>
      <polyline fill="none" stroke="#0052FF" strokeWidth="2" points={points.map((p, i) => `${x(i)},${y(p.temp)}`).join(' ')} />
      {points.map((p, i) => (
        <circle key={`${p.epoch}-${p.seq}`} cx={x(i)} cy={y(p.temp)} r="3" fill={p.temp > 8 || !p.mains_ok ? '#E11D48' : '#0052FF'}>
          <title>{`${p.temp.toFixed(1)}°C · ${new Date(p.ts * 1000).toLocaleTimeString(t.locale)}`}</title>
        </circle>
      ))}
    </svg>
  )
}

export default function Operator({ t, live }) {
  const history = usePoll(BASE + '/readings?limit=100', 30000)
  const bookings = usePoll(BASE + '/bookings', 5000, live.tick)
  const events = usePoll(BASE + '/events', 5000, live.tick)
  const [points, setPoints] = useState([])

  useEffect(() => {
    const incoming = [...(history || []), ...(live.latest ? [live.latest] : [])].map((r) => ({ ...r, temp: Number(r.temp) }))
    setPoints((old) => {
      const byKey = new Map([...old, ...incoming].map((r) => [`${r.epoch}-${r.seq}`, r]))
      return [...byKey.values()].sort((a, b) => a.epoch - b.epoch || a.seq - b.seq).slice(-100)
    })
  }, [history, live.latest])

  const r = live.latest
  return (
    <div className="space-y-4">
      <div className="card">
        <h2 className="font-extrabold">{t('chart')}</h2>
        <Chart points={points} t={t} />
        {r && (
          <div className="flex flex-wrap gap-2">
            <span className="pill">{t('temp')} {r.temp.toFixed(1)}°C</span>
            <span className="pill">{t('hum')} {r.humidity.toFixed(1)}%</span>
            <span className="pill">{t('doorL')} {t(r.door_open ? 'open' : 'closed')}</span>
            <span className="pill">{t('mains')} {t(r.mains_ok ? 'on' : 'off')}</span>
            <span className="pill font-mono">{r.epoch} / {r.seq}</span>
          </div>
        )}
      </div>
      <div className="card overflow-x-auto">
        <h2 className="mb-2 font-extrabold">{t('bookings')}</h2>
        <table className="w-full text-left text-sm">
          <thead><tr>{['name', 'crates', 'paid', 'status', 'verdict', 'refund', 'refundId'].map((k) => <th key={k} className="p-2">{t(k)}</th>)}</tr></thead>
          <tbody>
            {bookings?.map((b) => (
              <tr key={b.id} className="border-t border-slate-100">
                <td className="p-2">{b.farmer_name}</td>
                <td className="p-2">{b.crates}</td>
                <td className="p-2">{b.status === 'created' ? '—' : rupees(b.amount_paise)}</td>
                <td className="p-2">{t(b.status)}</td>
                <td className="p-2">{b.verdict ? t('v_' + b.verdict) : '—'}</td>
                <td className="p-2">{b.refund_paise ? `${rupees(b.refund_paise)} · ${t(b.refund_status)}` : '—'}</td>
                <td className="p-2 font-mono text-xs">{b.razorpay_refund_id || '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h2 className="mb-2 font-extrabold">{t('events')}</h2>
        {events?.length === 0 && <p>{t('empty')}</p>}
        {events?.map((e) => (
          <p key={e.id} className="border-t border-slate-100 py-2 text-sm">
            <b className={e.kind === 'operator' ? 'text-[#E11D48]' : 'text-[#D97706]'}>{t('v_' + e.kind)}</b> · {e.farmer_name} · {t.reason(e.reason)} · {new Date(e.detected_at).toLocaleString(t.locale)}
          </p>
        ))}
      </div>
    </div>
  )
}
