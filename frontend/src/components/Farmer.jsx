import { useEffect, useState } from 'react'
import { api, usePoll } from '../lib/api.js'
import { rupees } from '../lib/i18n.js'

const load = () => { try { return JSON.parse(localStorage.getItem('frostpay')) } catch { return null } }
const loadCheckout = () => new Promise((ok, fail) => {
  if (window.Razorpay) return ok()
  const s = document.createElement('script')
  s.src = 'https://checkout.razorpay.com/v1/checkout.js'
  s.onload = ok
  s.onerror = () => fail({ status: 0 })
  document.body.appendChild(s)
})

export default function Farmer({ t, live, health, device }) {
  const [pass, setPass] = useState(load)
  const [form, setForm] = useState({ farmer_name: '', crates: 5, hours: 24 })
  const [code, setCode] = useState('')
  const [door, setDoor] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const path = pass && `/api/bookings/${pass.booking_id}`
  const outcome = usePoll(path && path + '/outcome', 4000, live.tick)

  useEffect(() => {
    try { localStorage.setItem('frostpay', JSON.stringify(pass)) } catch { /* private mode */ }
  }, [pass])

  const run = async (fn) => {
    setBusy(true); setError(null)
    try { await fn() } catch (e) { setError(e.status ?? 0); setDoor('') }
    setBusy(false)
  }
  const book = () => run(async () => {
    setDoor('')
    setPass(await api('/api/bookings', { ...form, farmer_name: form.farmer_name || 'Ramesh', crates: +form.crates, hours: +form.hours }))
  })
  const activate = async (proof) => {
    const res = await api(`${path}/${proof ? 'verify-payment' : 'mock-pay'}`, proof || {})
    setPass((p) => ({ ...p, otp: res.otp, proof }))
  }
  const pay = () => run(async () => {
    if (health?.payments === 'mock') return activate()
    await loadCheckout()
    new window.Razorpay({ key: pass.key_id, order_id: pass.order_id, name: 'FrostPay', handler: (proof) => run(() => activate(proof)) }).open()
  })
  const unlock = () => run(async () => {
    setDoor('waiting')
    const { cmd_id } = await api(path + '/unlock', { otp: code })
    for (let i = 0; i < 20; i++) {
      const booking = await api(path)
      if (booking.unlocks.some((u) => u.cmd_id === cmd_id && u.acked_at)) return setDoor('opened')
      await new Promise((r) => setTimeout(r, 1000))
    }
    setDoor('noack')
  })

  const refund = outcome?.refund
  const temp = live.latest?.temp
  const [banner, tone] =
    outcome?.verdict === 'operator' ? [`${t(refund?.status === 'processed' ? 'sent' : 'due')} ${refund ? rupees(refund.amount_paise) : ''}`, 'bg-[#E11D48]']
    : outcome?.verdict === 'user' ? [t('door'), 'bg-[#D97706]']
    : device !== 'online' || !live.connected || !live.latest ? [t('nodata'), 'bg-slate-500']
    : live.breach?.active ? [t('watching'), 'bg-[#D97706]'] : [t('safe'), 'bg-[#059669]']

  return (
    <div className="mx-auto max-w-md space-y-4">
      <div className={`rounded-2xl p-5 text-center text-white ${tone}`}>
        <div className="text-6xl font-extrabold">{temp != null ? temp.toFixed(1) : '--'}°C</div>
        <div className="mt-2 text-lg font-semibold">{banner}</div>
      </div>
      {error != null && <div className="rounded-xl bg-rose-100 p-3 font-semibold text-rose-700">{t.error(error)}</div>}
      {!pass ? (
        <div className="card space-y-3">
          <h2 className="font-extrabold">{t('book')}</h2>
          {['farmer_name', 'crates', 'hours'].map((k) => (
            <label key={k} className="block text-sm">{t(k === 'farmer_name' ? 'name' : k)}
              <input className="input" type={k === 'farmer_name' ? 'text' : 'number'} min="1" max={k === 'crates' ? 100 : 720} maxLength="60"
                value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
            </label>
          ))}
          <button className="btn w-full" disabled={busy} onClick={book}>{t('create')}</button>
        </div>
      ) : (
        <div className="card space-y-3">
          <div className="text-xs">{t('booking')}: <span className="font-mono break-all">{pass.booking_id}</span></div>
          {!pass.otp ? (
            <button className="btn w-full" disabled={busy || !health} onClick={pay}>
              {t(health?.payments === 'mock' ? 'payMock' : 'pay')} {rupees(pass.amount_paise)}
            </button>
          ) : (
            <>
              <div className="rounded-xl bg-slate-100 p-3 text-center">
                <div className="text-sm">{t('otp')}</div>
                <div className="font-mono text-4xl tracking-widest">{pass.otp}</div>
                <button className="text-sm text-[#0052FF] underline" disabled={busy} onClick={() => run(() => activate(pass.proof))}>{t('newOtp')}</button>
              </div>
              <div className="flex h-4 overflow-hidden rounded-full bg-[#059669]">
                <div className="bg-[#E11D48]" style={{ width: `${refund ? (refund.amount_paise / pass.amount_paise) * 100 : 0}%` }} />
              </div>
              <div className="flex justify-between text-sm">
                <span>{t('paid')} {rupees(pass.amount_paise)}</span>
                <span>{refund ? `${t('refund')} ${rupees(refund.amount_paise)} · ${t(refund.status)}` : t('kept')}</span>
              </div>
              {refund?.razorpay_refund_id && <div className="font-mono text-xs break-all">{refund.razorpay_refund_id}</div>}
              <input className="input text-center font-mono text-2xl" inputMode="numeric" maxLength="6" placeholder={t('enter')}
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
              <button className="btn w-full" disabled={busy || code.length !== 6} onClick={unlock}>{t('unlock')}</button>
              {door && <div className="text-center font-semibold">{door === 'waiting' && <span className="mr-2 inline-block animate-spin">◌</span>}{t(door)}</div>}
            </>
          )}
          <button className="text-sm underline" onClick={() => { setPass(null); setError(null); setCode(''); setDoor('') }}>{t('reset')}</button>
        </div>
      )}
    </div>
  )
}
