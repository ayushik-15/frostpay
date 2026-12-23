import { useEffect, useState } from 'react'
import { api, usePoll } from '../lib/api.js'
import { rupees } from '../lib/i18n.js'

const RATE_PAISE_PER_CRATE_HR = 200

const load = () => {
  try {
    return JSON.parse(localStorage.getItem('frostpay'))
  } catch {
    return null
  }
}

const loadCheckout = () =>
  new Promise((ok, fail) => {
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
  const isHi = t.locale === 'hi-IN'

  useEffect(() => {
    try {
      localStorage.setItem('frostpay', JSON.stringify(pass))
    } catch {
      /* private mode */
    }
  }, [pass])

  const run = async (fn) => {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e.status ?? 0)
      setDoor('')
    }
    setBusy(false)
  }

  const book = () =>
    run(async () => {
      setDoor('')
      setPass(
        await api('/api/bookings', {
          ...form,
          farmer_name: form.farmer_name || 'Ramesh',
          crates: +form.crates,
          hours: +form.hours,
        })
      )
    })

  const activate = async (proof) => {
    const res = await api(`${path}/${proof ? 'verify-payment' : 'mock-pay'}`, proof || {})
    setPass((p) => ({ ...p, otp: res.otp, proof }))
  }

  const pay = () =>
    run(async () => {
      if (health?.payments === 'mock') return activate()
      await loadCheckout()
      new window.Razorpay({
        key: pass.key_id,
        order_id: pass.order_id,
        name: 'FrostPay',
        handler: (proof) => run(() => activate(proof)),
      }).open()
    })

  const unlock = () =>
    run(async () => {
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
  const latest = live.latest
  const tempNum = latest?.temp != null ? Number(latest.temp) : null
  const humNum = latest?.humidity != null ? Number(latest.humidity) : null
  const hasTelemetry = device === 'online' && live.connected && Boolean(latest)

  const [banner, tone] =
    outcome?.verdict === 'operator'
      ? [
          `${t(refund?.status === 'processed' ? 'sent' : 'due')} ${refund ? rupees(refund.amount_paise) : ''}`,
          'bg-[#E11D48]',
        ]
      : outcome?.verdict === 'user'
        ? [t('door'), 'bg-[#D97706]']
        : !hasTelemetry
          ? [t('nodata'), 'bg-slate-600']
          : live.breach?.active
            ? [t('watching'), 'bg-[#D97706]']
            : [t('safe'), 'bg-[#059669]']

  const cratesNum = Math.max(0, +form.crates || 0)
  const hoursNum = Math.max(0, +form.hours || 0)
  const estPaise = cratesNum * hoursNum * RATE_PAISE_PER_CRATE_HR
  const refundPct =
    refund && pass?.amount_paise ? Math.min(100, (refund.amount_paise / pass.amount_paise) * 100) : 0

  const currentStep = !pass ? 1 : !pass.otp ? 2 : 3
  const steps = isHi
    ? ['1. बुकिंग', '2. एस्क्रो भुगतान', '3. OTP अनलॉक']
    : ['1. Book Space', '2. Lock Escrow', '3. OTP Unlock']

  const guarantees = isHi
    ? [
        ['≤ 8.0°C कूलिंग गारंटी', 'तापमान बढ़ने या बिजली कटने पर स्वचालित प्रो-राटा रिफ़ंड।'],
        ['OTP हार्डवेयर लॉक', 'चैम्बर रिले केवल आपके 6-अंकीय OTP और लाइव पुष्टि से खुलता है।'],
        ['SHA-256 साक्ष्य चेन', 'हर सेंसर रीडिंग क्रिप्टोग्राफ़िक रूप से जुड़ी और सत्यापन योग्य है।'],
      ]
    : [
        ['≤ 8.0°C Cooling SLA', 'Automatic pro-rata refund if cooling fails or mains power cuts.'],
        ['OTP Hardware Relay', 'Chamber door unlocks only with your 6-digit OTP + live ACK.'],
        ['SHA-256 Hash Chain', 'Every sensor reading is hash-linked and verifiable in browser.'],
      ]

  return (
    <div className="grid items-start gap-5 lg:grid-cols-12">
      {/* Left Column: Live Chamber Telemetry + SLA Guarantee */}
      <div className="space-y-4 lg:col-span-5">
        <div className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-sm">
          <div className={`px-6 py-7 text-center text-white transition-colors duration-300 ${tone}`}>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold tracking-wide">
              <span>CH-04</span>
              <span>·</span>
              <span>{isHi ? 'सीमा ≤ 8.0°C' : 'SLA ≤ 8.0°C'}</span>
            </div>
            <div className="mt-3 font-mono text-6xl font-extrabold tracking-tight sm:text-7xl">
              {tempNum != null ? tempNum.toFixed(1) : '--'}°C
            </div>
            <div className="mt-2 text-base font-semibold sm:text-lg">{banner}</div>
          </div>

          <div className="grid grid-cols-3 divide-x divide-slate-200 bg-white text-center">
            <div className="px-2 py-3.5">
              <div className="text-xs font-medium text-slate-500">{t('hum')}</div>
              <div className="mt-1 font-mono text-sm font-bold text-slate-900">
                {humNum != null ? `${humNum.toFixed(0)}%` : '--'}
              </div>
            </div>
            <div className="px-2 py-3.5">
              <div className="text-xs font-medium text-slate-500">{t('doorL')}</div>
              <div
                className={`mt-1 text-sm font-bold ${
                  !latest ? 'text-slate-400' : latest.door_open ? 'text-amber-600' : 'text-emerald-700'
                }`}
              >
                {latest ? t(latest.door_open ? 'open' : 'closed') : '--'}
              </div>
            </div>
            <div className="px-2 py-3.5">
              <div className="text-xs font-medium text-slate-500">{t('mains')}</div>
              <div
                className={`mt-1 text-sm font-bold ${
                  !latest ? 'text-slate-400' : latest.mains_ok ? 'text-emerald-700' : 'text-rose-600'
                }`}
              >
                {latest ? t(latest.mains_ok ? 'on' : 'off') : '--'}
              </div>
            </div>
          </div>
        </div>

        <div className="card space-y-3.5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-extrabold tracking-tight text-slate-900">
              {isHi ? 'एस्क्रो सुरक्षा गारंटी' : 'Automated Escrow Protection'}
            </h3>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-bold text-emerald-700">
              {isHi ? 'सक्रिय नियम' : 'Smart SLA'}
            </span>
          </div>

          <ul className="space-y-3">
            {guarantees.map(([title, desc]) => (
              <li key={title} className="flex items-start gap-2.5">
                <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#0052FF]/10 text-[#0052FF]">
                  <svg
                    className="h-3.5 w-3.5"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="m20 6-11 11-5-5" />
                  </svg>
                </span>
                <div>
                  <div className="text-sm font-bold text-slate-800">{title}</div>
                  <p className="text-xs leading-relaxed text-slate-500">{desc}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Right Column: Booking, Escrow Payment, and OTP Unlock */}
      <div className="space-y-4 lg:col-span-7">
        {error != null && (
          <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-700">
            {t.error(error)}
          </div>
        )}

        <div className="card space-y-5">
          {/* 3-Step Workflow Strip */}
          <div className="grid grid-cols-3 gap-2">
            {steps.map((label, idx) => {
              const stepNum = idx + 1
              const done = currentStep > stepNum
              const active = currentStep === stepNum
              return (
                <div
                  key={label}
                  className={`rounded-lg border px-2.5 py-2 text-center text-xs font-bold transition-colors ${
                    active
                      ? 'border-[#0052FF] bg-[#0052FF]/5 text-[#0052FF]'
                      : done
                        ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                        : 'border-slate-200 bg-slate-50 text-slate-400'
                  }`}
                >
                  {label}
                </div>
              )
            })}
          </div>

          {!pass ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-xl font-extrabold tracking-tight text-slate-900">{t('book')}</h2>
                <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 font-mono text-xs font-semibold text-slate-600">
                  {isHi ? '₹2 / क्रेट / घंटा' : '₹2 / crate / hr'}
                </span>
              </div>

              <label className="block space-y-1.5 text-sm font-semibold text-slate-700">
                <span>{t('name')}</span>
                <input
                  className="input"
                  type="text"
                  maxLength="60"
                  placeholder={isHi ? 'जैसे: रमेश कुमार' : 'e.g. Ramesh Kumar'}
                  value={form.farmer_name}
                  onChange={(e) => setForm({ ...form, farmer_name: e.target.value })}
                />
              </label>

              <div className="grid grid-cols-2 gap-3">
                <label className="block space-y-1.5 text-sm font-semibold text-slate-700">
                  <span>{t('crates')}</span>
                  <input
                    className="input font-mono"
                    type="number"
                    min="1"
                    max="100"
                    value={form.crates}
                    onChange={(e) => setForm({ ...form, crates: e.target.value })}
                  />
                </label>

                <label className="block space-y-1.5 text-sm font-semibold text-slate-700">
                  <span>{t('hours')}</span>
                  <input
                    className="input font-mono"
                    type="number"
                    min="1"
                    max="720"
                    value={form.hours}
                    onChange={(e) => setForm({ ...form, hours: e.target.value })}
                  />
                </label>
              </div>

              <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-4 py-3.5">
                <div>
                  <div className="text-xs font-semibold text-slate-500">
                    {isHi ? 'अनुमानित एस्क्रो राशि' : 'Estimated Escrow Deposit'}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-slate-500">
                    {cratesNum} × {hoursNum}h × ₹2
                  </div>
                </div>
                <div className="font-mono text-2xl font-extrabold text-slate-900">
                  {rupees(estPaise)}
                </div>
              </div>

              <button className="btn w-full text-base" disabled={busy} onClick={book}>
                {t('create')}
              </button>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5">
                <span className="text-xs font-semibold text-slate-500">{t('booking')}</span>
                <span className="font-mono text-xs font-semibold text-slate-800 break-all">
                  {pass.booking_id}
                </span>
              </div>

              {!pass.otp ? (
                <div className="space-y-4">
                  <div className="rounded-xl border border-[#0052FF]/20 bg-[#0052FF]/5 p-4 text-center">
                    <div className="text-xs font-semibold text-slate-600">
                      {isHi ? 'सुरक्षित एस्क्रो में जमा की जाने वाली राशि' : 'Amount to lock in SLA escrow'}
                    </div>
                    <div className="mt-1 font-mono text-3xl font-extrabold text-slate-900">
                      {rupees(pass.amount_paise)}
                    </div>
                  </div>
                  <button className="btn w-full text-base" disabled={busy || !health} onClick={pay}>
                    {t(health?.payments === 'mock' ? 'payMock' : 'pay')} {rupees(pass.amount_paise)}
                  </button>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-center">
                    <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                      {t('otp')}
                    </div>
                    <div className="mt-1 font-mono text-4xl font-extrabold tracking-widest text-slate-900">
                      {pass.otp}
                    </div>
                    <button
                      type="button"
                      className="mt-2 cursor-pointer text-xs font-semibold text-[#0052FF] underline hover:text-[#0044D6]"
                      disabled={busy}
                      onClick={() => run(() => activate(pass.proof))}
                    >
                      {t('newOtp')}
                    </button>
                  </div>

                  {/* Escrow vs Refund Split Meter */}
                  <div className="space-y-2 rounded-xl border border-slate-200 p-3.5">
                    <div className="flex h-3.5 overflow-hidden rounded-full bg-[#059669]">
                      <div
                        className="bg-[#E11D48] transition-all duration-500"
                        style={{ width: `${refundPct}%` }}
                      />
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-semibold">
                      <span className="text-slate-700">
                        {t('paid')} <span className="font-mono">{rupees(pass.amount_paise)}</span>
                      </span>
                      <span className={refund ? 'text-rose-600' : 'text-emerald-700'}>
                        {refund
                          ? `${t('refund')} ${rupees(refund.amount_paise)} · ${t(refund.status)}`
                          : t('kept')}
                      </span>
                    </div>
                    {refund?.razorpay_refund_id && (
                      <div className="rounded-lg bg-rose-50 px-2.5 py-1.5 font-mono text-xs text-rose-700 break-all">
                        {refund.razorpay_refund_id}
                      </div>
                    )}
                  </div>

                  {/* OTP Unlock Controls */}
                  <div className="space-y-2.5">
                    <input
                      className="input text-center font-mono text-2xl tracking-widest"
                      inputMode="numeric"
                      maxLength="6"
                      placeholder={t('enter')}
                      value={code}
                      onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
                    />
                    <button
                      className="btn w-full text-base"
                      disabled={busy || code.length !== 6}
                      onClick={unlock}
                    >
                      {t('unlock')}
                    </button>
                  </div>

                  {door && (
                    <div
                      className={`rounded-xl px-4 py-3 text-center text-sm font-bold ${
                        door === 'opened'
                          ? 'border border-emerald-200 bg-emerald-50 text-emerald-700'
                          : door === 'noack'
                            ? 'border border-amber-200 bg-amber-50 text-amber-800'
                            : 'border border-slate-200 bg-slate-50 text-slate-700'
                      }`}
                    >
                      {door === 'waiting' && (
                        <span className="mr-2 inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-[#0052FF] border-t-transparent align-middle" />
                      )}
                      {t(door)}
                    </div>
                  )}
                </div>
              )}

              <div className="border-t border-slate-100 pt-3 text-right">
                <button
                  type="button"
                  className="cursor-pointer text-sm font-semibold text-slate-500 underline hover:text-slate-900"
                  onClick={() => {
                    setPass(null)
                    setError(null)
                    setCode('')
                    setDoor('')
                  }}
                >
                  {t('reset')}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}