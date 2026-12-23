import { useState } from 'react'
import { useLive, usePoll } from './lib/api.js'
import { translator } from './lib/i18n.js'
import Farmer from './components/Farmer.jsx'
import Operator from './components/Operator.jsx'
import Verifier from './components/Verifier.jsx'

const VIEWS = { farmer: Farmer, operator: Operator, verifier: Verifier }

const NAV_ICONS = {
  farmer: (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
      <path d="m9 12 2 2 4-4" />
    </svg>
  ),
  operator: (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 3v18h18" />
      <path d="m19 9-5 5-4-4-3 3" />
    </svg>
  ),
  verifier: (
    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="11" width="18" height="11" rx="2" />
      <path d="M7 11V7a5 5 0 0 1 10 0v4" />
    </svg>
  ),
}

export default function App() {
  const [lang, setLang] = useState('en')
  const [view, setView] = useState('farmer')
  const t = translator(lang)
  const live = useLive()
  const health = usePoll('/health', 8000)
  const device = live.status || health?.devices?.['CH-04'] || 'unknown'
  const View = VIEWS[view]
  const isOnline = device === 'online'

  return (
    <div className="min-h-screen pb-10">
      <header className="no-print sticky top-0 z-30 border-b border-slate-200/90 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.04)]">
        <div className="mx-auto max-w-5xl px-4 py-3.5 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#0052FF] text-white shadow-sm shadow-[#0052FF]/30"
                aria-hidden="true"
              >
                <svg className="h-6 w-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M12 2v20M2 12h20M4.93 4.93l14.14 14.14M19.07 4.93 4.93 19.07" />
                  <circle cx="12" cy="12" r="2.8" fill="#0052FF" />
                </svg>
              </div>
              <div>
                <h1 className="text-3xl sm:text-4xl font-extrabold leading-none tracking-tight text-slate-900">
                  Frost<span className="text-[#0052FF]">Pay</span>
                </h1>
                <p className="mt-1 text-xs font-medium text-slate-500">
                  {lang === 'en' ? 'IoT Cold-Storage Escrow & SLA Audit' : 'स्मार्ट कोल्ड-स्टोरेज एस्क्रो और ऑडिट'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-bold tracking-wide ${
                  isOnline
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                    : 'border-rose-200 bg-rose-50 text-rose-700'
                }`}
              >
                <span className={`h-2 w-2 rounded-full ${isOnline ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                CH-04 · {t(device)}
              </span>

              <span className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700">
                <span className="relative flex h-2.5 w-2.5">
                  {live.connected && (
                    <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
                  )}
                  <span className={`relative inline-flex h-2.5 w-2.5 rounded-full ${live.connected ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                </span>
                {t('liveFeed')}
              </span>

              <button
                type="button"
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-[#0052FF]/25 bg-[#0052FF]/5 px-3.5 py-1.5 text-xs font-bold text-[#0052FF] transition-all duration-150 hover:bg-[#0052FF]/10"
                onClick={() => setLang(lang === 'en' ? 'hi' : 'en')}
              >
                <svg className="h-3.5 w-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="10" />
                  <path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
                </svg>
                {lang === 'en' ? 'हिन्दी' : 'English'}
              </button>
            </div>
          </div>

          <nav className="mt-3.5 flex flex-wrap gap-1.5 rounded-xl border border-slate-200/80 bg-slate-100/90 p-1">
            {Object.keys(VIEWS).map((k) => {
              const active = view === k
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => setView(k)}
                  className={`flex flex-1 min-w-30 items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-semibold cursor-pointer transition-all duration-150 ${
                    active
                      ? 'bg-[#0F172A] text-white shadow-sm'
                      : 'text-slate-600 hover:bg-white/70 hover:text-slate-900'
                  }`}
                >
                  {NAV_ICONS[k]}
                  <span>{t(k)}</span>
                </button>
              )
            })}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-4 px-4 pt-5 sm:px-6">
        {!health && (
          <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-900">
            <span className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-amber-600 border-t-transparent" />
            <span>{t('waking')}</span>
          </div>
        )}

        <div className="no-print flex items-center gap-2 rounded-lg border border-slate-200/70 bg-white/80 px-3 py-1.5 text-xs text-slate-500">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#0052FF]" />
          <span>{t('sim')}</span>
        </div>

        <View t={t} live={live} health={health} device={device} />
      </main>
    </div>
  )
}