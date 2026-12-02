// ─── SCAN LICENCE BUTTON ─────────────────────────────────────────────────────
// Next to a licence-number field: take a photo (phones open the camera) or choose an image, read it in the browser
// (lib/licenceScan.ts) and fill the form. Says what it found so the person checks it against the card; typing the
// number by hand always works.
import { useRef, useState } from 'react'
import type { LicenceFields } from '../../lib/licenceScan'

interface Props {
  onRead: (fields: LicenceFields) => void
}

export default function LicenceScanButton({ onRead }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState(0)
  const [message, setMessage] = useState<{ tone: 'ok' | 'warn'; text: string } | null>(null)

  async function read(file: File | undefined) {
    if (!file) return
    if (!file.type.startsWith('image/')) { setMessage({ tone: 'warn', text: 'Choose a photo of the licence (JPG or PNG).' }); return }
    setBusy(true); setProgress(0); setMessage(null)
    try {
      const { scanLicence } = await import('../../lib/licenceScan')
      const found = await scanLicence(file, setProgress)
      if (!found.licenceNumber) {
        setMessage({ tone: 'warn', text: 'Could not find a licence number in the photo. Try a sharper, straight-on photo in good light, or type it in.' })
        return
      }
      onRead(found)
      const extra = [found.name && `name ${found.name}`, found.validTill && `valid till ${found.validTill.split('-').reverse().join('-')}`].filter(Boolean).join(', ')
      setMessage(found.expired
        ? { tone: 'warn', text: `Read ${found.licenceNumber}${extra ? ` (${extra})` : ''}. This licence has expired.` }
        : { tone: 'ok', text: `Read ${found.licenceNumber}${extra ? ` (${extra})` : ''}. Check it against the card.` })
    } catch {
      setMessage({ tone: 'warn', text: 'The licence could not be read on this device. Type the number in instead.' })
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''     // the same photo can be chosen again
    }
  }

  return (
    <div className="space-y-1">
      <input ref={input} type="file" accept="image/*" capture="environment" className="hidden" aria-label="Photo of the driving licence"
        onChange={e => read(e.target.files?.[0])} />
      <button type="button" onClick={() => input.current?.click()} disabled={busy}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-60">
        <svg viewBox="0 0 24 24" className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2" /><path d="M7 12h10" />
        </svg>
        {busy ? `Reading licence… ${Math.round(progress * 100)}%` : 'Scan licence'}
      </button>
      {message && <p role="status" className={`text-xs ${message.tone === 'ok' ? 'text-emerald-700' : 'text-amber-700'}`}>{message.text}</p>}
      {!message && !busy && <p className="text-[11px] text-slate-400">Read on this device; the photo isn't uploaded or kept.</p>}
    </div>
  )
}
