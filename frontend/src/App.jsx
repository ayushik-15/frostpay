import { useState } from 'react'
import { useLive, usePoll } from './lib/api.js'
import { translator } from './lib/i18n.js'
import Farmer from './components/Farmer.jsx'
import Operator from './components/Operator.jsx'
import Verifier from './components/Verifier.jsx'

const VIEWS = { farmer: Farmer, operator: Operator, verifier: Verifier }

export default function App() {
  const [lang, setLang] = useState('en')
  const [view, setView] = useState('farmer')
  const t = translator(lang)
  const live = useLive()
  const health = usePoll('/health', 8000)
  const device = live.status || health?.devices?.['CH-04'] || 'unknown'
  const View = VIEWS[view]

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4">
      <header className="no-print flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-2xl font-extrabold text-[#0052FF]">FrostPay</h1>
        <span className={`pill ${device === 'online' ? 'text-[#059669]' : 'text-[#E11D48]'}`}>CH-04 · {t(device)}</span>
        <span className="pill"><span className={live.connected ? 'text-[#059669]' : 'text-[#E11D48]'}>●</span> {t('liveFeed')}</span>
        <button className="pill" onClick={() => setLang(lang === 'en' ? 'hi' : 'en')}>{lang === 'en' ? 'हिन्दी' : 'English'}</button>
        <nav className="flex w-full gap-2">
          {Object.keys(VIEWS).map((k) => (
            <button key={k} className={`pill ${view === k ? '!bg-[#0F172A] text-white' : ''}`} onClick={() => setView(k)}>{t(k)}</button>
          ))}
        </nav>
      </header>
      {!health && <div className="rounded-xl bg-amber-100 p-3 font-semibold">{t('waking')}</div>}
      <p className="text-xs text-slate-500">{t('sim')}</p>
      <View t={t} live={live} health={health} device={device} />
    </div>
  )
}
